"""Hidden collaborative lift for the swipe feed. Not an API field.

The peer read runs only when FUND_COLLAB_SIGNALS is exactly "1". Scores stay
in the ranker. Nothing here adds a response field, a table, or a log line,
and liked tickers are never written next to a user id.
"""

from __future__ import annotations

import json
import os
from typing import NamedTuple

from sqlalchemy import distinct, func
from sqlalchemy.orm import Session

from app.interests import ALLOWED_INTERESTS
from app.models import Company, Dislike, Like
from app.seed.load_seed import SEED_PATH

MIN_QUALIFYING_PEERS = 10
MIN_LIKES_PER_PEER = 2
MIN_CO_LIKES = 3
STRONG_CO_LIKES = 5
# co_likes / total_L >= 1/4 and >= 2/5. Integer math so the edges are exact.
_PLUS_ONE_NUMERATOR = 1
_PLUS_ONE_DENOMINATOR = 4
_PLUS_TWO_NUMERATOR = 2
_PLUS_TWO_DENOMINATOR = 5

_SEEDS: frozenset[str] | None = None
_ALLOWED = set(ALLOWED_INTERESTS)


class PeerSignals(NamedTuple):
    """Peer likes and dislikes keyed by ticker. User ids never leave this process."""

    likes_by_ticker: dict[str, set[str]]
    dislikes_by_ticker: dict[str, set[str]]


def collab_signals_enabled() -> bool:
    """True only for the exact string \"1\". Unset, \"\", \"0\", and \"true\" are off."""
    return os.getenv("FUND_COLLAB_SIGNALS") == "1"


def active_seed_tickers() -> frozenset[str]:
    """The active seed tickers. Collaborative lifts never leave this set."""
    global _SEEDS
    if _SEEDS is None:
        _SEEDS = _load_active_seed_tickers()
    return _SEEDS


def pair_collab_points(co_likes: int, co_dislikes: int, total_l: int) -> int:
    """0, +1, or +2 for one same-interest pair. 0 when a threshold fails."""
    if total_l <= 0 or co_likes < MIN_CO_LIKES or co_likes <= co_dislikes:
        return 0
    if co_likes >= STRONG_CO_LIKES and _rate_at_least(
        co_likes, total_l, _PLUS_TWO_NUMERATOR, _PLUS_TWO_DENOMINATOR
    ):
        return 2
    if co_likes >= MIN_CO_LIKES and _rate_at_least(
        co_likes, total_l, _PLUS_ONE_NUMERATOR, _PLUS_ONE_DENOMINATOR
    ):
        return 1
    return 0


def collab_scores(
    db: Session,
    *,
    user_id: str,
    user_interests: set[str],
    liked_tickers: list[str],
    tags_by_ticker: dict[str, set[str]],
    candidate_tickers: set[str],
) -> dict[str, int]:
    """collab_score for each candidate that earns +1 or +2. Missing means 0.

    Returns {} without reading other users when the flag is off, or when the
    user has no liked seed that sits in a picked interest. The caller adds the
    number to rank_score and does not put it on the card.
    """
    if not collab_signals_enabled():
        return {}
    picked = {interest for interest in user_interests if interest in _ALLOWED}
    seeds = active_seed_tickers()
    anchors: list[tuple[str, set[str]]] = []
    for ticker in dict.fromkeys(liked_tickers):
        if ticker not in seeds:
            continue
        tags = _tags(tags_by_ticker, ticker)
        if tags & picked:
            anchors.append((ticker, tags))
    if not anchors or not picked:
        return {}

    signals = query_peer_signals(db, user_id)
    if signals is None:
        return {}

    anchor_tickers = {ticker for ticker, _tags_l in anchors}
    scores: dict[str, int] = {}
    for candidate in candidate_tickers:
        if candidate not in seeds or candidate in anchor_tickers:
            continue
        candidate_tags = _tags(tags_by_ticker, candidate)
        best = 0
        for anchor, anchor_tags in anchors:
            if anchor == candidate:
                continue
            if not (anchor_tags & candidate_tags & picked):
                continue
            points = _pair_points(signals, anchor, candidate)
            if points > best:
                best = points
                if best == 2:
                    break
        if best:
            scores[candidate] = best
    return scores


def query_peer_signals(db: Session, user_id: str) -> PeerSignals | None:
    """The only read of other users' likes and dislikes.

    None when fewer than 10 other users each have two or more distinct likes.
    Callers must not invoke this while collaborative signals are off.
    """
    rows = (
        db.query(Like.user_id)
        .filter(Like.user_id != user_id)
        .group_by(Like.user_id)
        .having(func.count(distinct(Like.ticker)) >= MIN_LIKES_PER_PEER)
        .all()
    )
    peer_ids = {row[0] for row in rows}
    peer_ids.discard(user_id)
    if len(peer_ids) < MIN_QUALIFYING_PEERS:
        return None

    seeds = active_seed_tickers()
    peer_list = list(peer_ids)
    like_rows = (
        db.query(Like.user_id, Like.ticker)
        .join(Company, Company.ticker == Like.ticker)
        .filter(
            Like.user_id.in_(peer_list),
            Like.ticker.in_(seeds),
            Company.is_curated.is_(True),
        )
        .all()
    )
    dislike_rows = (
        db.query(Dislike.user_id, Dislike.ticker)
        .join(Company, Company.ticker == Dislike.ticker)
        .filter(
            Dislike.user_id.in_(peer_list),
            Dislike.ticker.in_(seeds),
            Company.is_curated.is_(True),
        )
        .all()
    )
    return PeerSignals(
        likes_by_ticker=_index(like_rows, user_id),
        dislikes_by_ticker=_index(dislike_rows, user_id),
    )


def _pair_points(signals: PeerSignals, anchor: str, candidate: str) -> int:
    peers_l = signals.likes_by_ticker.get(anchor, set())
    total_l = len(peers_l)
    if total_l <= 0:
        return 0
    co_likes = len(peers_l & signals.likes_by_ticker.get(candidate, set()))
    co_dislikes = len(peers_l & signals.dislikes_by_ticker.get(candidate, set()))
    return pair_collab_points(co_likes, co_dislikes, total_l)


def _index(rows: list[tuple[str, str]], user_id: str) -> dict[str, set[str]]:
    by_ticker: dict[str, set[str]] = {}
    for peer_id, ticker in rows:
        if peer_id == user_id:
            continue
        by_ticker.setdefault(ticker, set()).add(peer_id)
    return by_ticker


def _tags(tags_by_ticker: dict[str, set[str]], ticker: str) -> set[str]:
    found = tags_by_ticker.get(ticker)
    if not found:
        return set()
    return set(found)


def _rate_at_least(co_likes: int, total_l: int, numerator: int, denominator: int) -> bool:
    """co_likes / total_l >= numerator / denominator, with no float rounding."""
    return co_likes * denominator >= total_l * numerator


def _load_active_seed_tickers() -> frozenset[str]:
    payload = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    tickers: set[str] = set()
    for raw in payload.get("companies") or []:
        if not isinstance(raw, dict):
            continue
        ticker = str(raw.get("ticker") or "").strip().upper()
        status = str(raw.get("status") or "active").strip().lower()
        if ticker and status == "active":
            tickers.add(ticker)
    return frozenset(tickers)
