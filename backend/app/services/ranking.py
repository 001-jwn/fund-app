"""Rank swipe cards from swipes and cached live rows. No network calls.

rank_score = swipe_score + live_score + collab_score. The result is not an API field.
collab_score is 0 unless FUND_COLLAB_SIGNALS is exactly "1", and the peer read
does not run otherwise. Live points come from the database only, and only when
Finnhub mode is on.
"""

from __future__ import annotations

import hashlib
import math
import random
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy.orm import Session

from app.interest_pills import match_details
from app.models import Company, CompanyInterest, CompanyInterestPill, EarningsCalendar
from app.services.cards import (
    DislikedCompany,
    LikedCompany,
    because_liked_name,
    company_is_curated,
    public_card,
)
from app.services.collab import collab_scores, collab_signals_enabled
from app.services.catalysts import NEW_YORK, SKEW
from app.services.live import finnhub_mode_label
from app.services.news import NO_RECENT_NEWS_MESSAGE, NO_RECENT_NEWS_SENTINEL

_AFFINITY_MIN = -4
_AFFINITY_MAX = 6
_LIVE_MAX = 8
_MOVE = 2.0
_NEWS_FRESH = timedelta(hours=48)
_EARNINGS_FETCH = timedelta(days=2)
_EARNINGS_AHEAD = timedelta(days=7)
_OPEN = (9, 30, 0, 0)
# Used only when a caller has no user_id, rng, or shuffle_seed. Not A–Z.
_DEFAULT_TIE_SEED = "fund-default"


def clean_sub_theme(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def price_for_display(
    company: Company,
    now: datetime | None = None,
) -> tuple[float, float] | None:
    """(price, percent) when the cached quote is usable. None otherwise.

    Finite price above zero, finite percent, New York quote date in 1971 or
    later, and the quote is not past now + SKEW. Naive timestamps are UTC.
    """
    now_utc = _as_utc(now)
    price = company.current_price
    pct = company.price_change_percent
    if not _finite(price) or price <= 0 or not _finite(pct):
        return None
    quote_at = _aware_utc(company.latest_quote_at)
    if quote_at is None or quote_at > now_utc + SKEW:
        return None
    try:
        local = quote_at.astimezone(NEW_YORK)
    except (OverflowError, OSError, ValueError, TypeError):
        return None
    if local.year < 1971:
        return None
    return float(price), float(pct)


def latest_trading_session_date(now: datetime | None = None):
    """The New York session date a quote has to fall on to count as notable.

    Saturday and Sunday use Friday. Monday–Friday before 9:30 AM uses the
    prior weekday. Monday–Friday at or after 9:30 AM uses that calendar day.
    """
    local = _as_utc(now).astimezone(NEW_YORK)
    day = local.date()
    weekday = day.weekday()
    clock = (local.hour, local.minute, local.second, local.microsecond)
    if weekday >= 5:
        return day - timedelta(days=weekday - 4)
    if clock < _OPEN:
        if weekday == 0:
            return day - timedelta(days=3)
        return day - timedelta(days=1)
    return day


def _pills_by_ticker(db: Session | None) -> dict[str, set[str]]:
    """Pill slugs keyed by ticker. A non-session db (tests) loads nothing."""
    if not isinstance(db, Session):
        return {}
    grouped: dict[str, set[str]] = {}
    for row in db.query(CompanyInterestPill).all():
        grouped.setdefault(row.ticker, set()).add(row.pill)
    return grouped


def build_ranked_cards(
    companies: list[Company],
    links_by_ticker: dict[str, list[CompanyInterest]],
    tags_by_ticker: dict[str, set[str]],
    user_interests: set[str],
    liked: list[LikedCompany],
    disliked: list[DislikedCompany] | None = None,
    earnings_by_ticker: dict[str, EarningsCalendar] | None = None,
    *,
    now: datetime | None = None,
    live_on: bool | None = None,
    db: Session | None = None,
    user_id: str | None = None,
    rng: random.Random | None = None,
    shuffle_seed: str | int | None = None,
) -> list[dict]:
    """Matching cards, highest rank_score first, then the mixing pass.

    Equal rank_score values break on a hash of the user id and the ticker.
    The same user keeps that order across calls. A different user id changes
    it, and the order is not A–Z. rng or shuffle_seed overrides the hash for
    tests. With neither and no user_id, the hash uses a fixed default.

    collab_score is folded into the sort key only. It is not stored on the card,
    so why_line and because_liked stay on the R1 path.
    """
    passed = list(disliked or [])
    calendars = earnings_by_ticker or {}
    moment = _as_utc(now)
    live = finnhub_mode_label() == "on" if live_on is None else live_on
    collab_by_ticker: dict[str, int] = {}
    if db is not None and user_id and liked and collab_signals_enabled():
        collab_by_ticker = collab_scores(
            db,
            user_id=user_id,
            user_interests=user_interests,
            liked_tickers=[like.ticker for like in liked],
            tags_by_ticker=tags_by_ticker,
            candidate_tickers={company.ticker for company in companies},
        )
    pills_by_ticker = _pills_by_ticker(db)
    scored: list[tuple[int, str, dict]] = []
    for company in companies:
        if not company_is_curated(company):
            continue
        links = links_by_ticker.get(company.ticker, [])
        presented = match_details(
            user_interests,
            [link.interest for link in links],
            pills_by_ticker.get(company.ticker, ()),
            {link.interest: link.why_line for link in links},
        )
        if presented is None:
            continue
        tags = tags_by_ticker.get(company.ticker, set())
        sub_theme = clean_sub_theme(company.sub_theme)
        score_interest = presented["score_interest"]
        swipe = swipe_score(score_interest, sub_theme, liked, passed)
        live_points = live_score(company, calendars.get(company.ticker), moment, live_on=live)
        card = public_card(
            company,
            SimpleNamespace(interest=score_interest, why_line=presented["why_line"]),
        )
        card["interest"] = presented["card_interest"]
        card["interest_pills"] = list(presented["interest_pills"])
        card["matched_pills"] = list(presented["matched_pills"])
        card["because_liked"] = _because_liked(
            tags,
            score_interest,
            sub_theme,
            user_interests,
            liked,
            passed,
        )
        rank = swipe + live_points + collab_by_ticker.get(company.ticker, 0)
        scored.append((rank, company.ticker, card))
    tokens = _tie_tokens(
        [ticker for _rank, ticker, _card in scored],
        user_id=user_id,
        rng=rng,
        shuffle_seed=shuffle_seed,
    )
    scored.sort(key=lambda item: (-item[0], tokens[item[1]], item[1]))
    ordered = [item[2] for item in scored]
    return apply_diversity(ordered, user_interests)


def swipe_score(
    interest: str,
    sub_theme: str | None,
    liked: list[LikedCompany],
    disliked: list[DislikedCompany],
) -> int:
    """interest_affinity + last_swipe_nudge + sub_theme_affinity."""
    return (
        interest_affinity(interest, liked, disliked)
        + last_swipe_nudge(interest, liked, disliked)
        + sub_theme_affinity(sub_theme, interest, liked, disliked)
    )


def interest_affinity(
    interest: str,
    liked: list[LikedCompany],
    disliked: list[DislikedCompany],
) -> int:
    raw = 2 * _count_interest(liked, interest) - _count_interest(disliked, interest)
    return _clamp(raw)


def sub_theme_affinity(
    sub_theme: str | None,
    interest: str,
    liked: list[LikedCompany],
    disliked: list[DislikedCompany],
) -> int:
    theme = clean_sub_theme(sub_theme)
    if theme is None:
        return 0
    raw = 3 * _count_sub(liked, theme, interest) - 2 * _count_sub(disliked, theme, interest)
    return _clamp(raw)


def last_swipe_nudge(
    interest: str,
    liked: list[LikedCompany],
    disliked: list[DislikedCompany],
) -> int:
    """+1 or -1 when the single latest swipe is in this interest, else 0.

    A like beats a dislike when created_at ties. If the winners still span
    different interest sets, or no swipe has a timestamp, the nudge is 0.
    """
    dated: list[tuple[datetime, int, frozenset[str]]] = []
    for swipe in liked:
        if swipe.created_at is not None:
            dated.append((swipe.created_at, 1, frozenset(swipe.tags)))
    for swipe in disliked:
        if swipe.created_at is not None:
            dated.append((swipe.created_at, 0, frozenset(swipe.tags)))
    if not dated:
        return 0
    best_time = max(item[0] for item in dated)
    at_best = [item for item in dated if item[0] == best_time]
    like_wins = any(item[1] == 1 for item in at_best)
    winners = [item for item in at_best if item[1] == (1 if like_wins else 0)]
    tag_sets = {item[2] for item in winners}
    if len(winners) > 1 and len(tag_sets) > 1:
        return 0
    tags = next(iter(tag_sets))
    if interest not in tags:
        return 0
    return 1 if like_wins else -1


def live_score(
    company: Company,
    earnings: EarningsCalendar | None,
    now: datetime | None = None,
    *,
    live_on: bool | None = None,
) -> int:
    """Cached signals only. 0 when live data is off. Capped at 8."""
    enabled = finnhub_mode_label() == "on" if live_on is None else live_on
    if not enabled:
        return 0
    moment = _as_utc(now)
    total = 0
    if _upcoming_earnings(earnings, moment):
        total += 3
    total += _news_points(company, moment)
    if price_for_display(company, moment) is not None:
        total += 1
        if _notable_move(company, moment):
            total += 2
    return min(total, _LIVE_MAX)


def apply_diversity(cards: list[dict], user_interests: set[str]) -> list[dict]:
    """Do not place the same interest twice in a row while another remains.

    Only when the user picked two or more interests and the remaining cards
    still span two or more interests. The list is already ranked, so the next
    card of a different interest is the highest one still left, including the
    per-user tie-break among equal scores. A single leftover interest keeps
    its sorted order, even when that is a run.
    """
    if len(user_interests) < 2:
        return list(cards)
    if len({card["interest"] for card in cards}) < 2:
        return list(cards)
    remaining = list(cards)
    ordered: list[dict] = []
    while remaining:
        if len({card["interest"] for card in remaining}) < 2:
            ordered.extend(remaining)
            break
        head = remaining[0]
        if ordered and head["interest"] == ordered[-1]["interest"]:
            index = next(
                i
                for i, card in enumerate(remaining)
                if card["interest"] != ordered[-1]["interest"]
            )
            ordered.append(remaining.pop(index))
        else:
            ordered.append(remaining.pop(0))
    return ordered


def _because_liked(
    tags: set[str],
    interest: str,
    sub_theme: str | None,
    user_interests: set[str],
    liked: list[LikedCompany],
    disliked: list[DislikedCompany],
) -> str | None:
    if interest_affinity(interest, liked, disliked) <= 0:
        return None
    theme = clean_sub_theme(sub_theme)
    if theme is not None:
        match = _most_recent_same_sub(theme, interest, liked)
        if match is not None:
            return match.company_name
        # A single-interest user does not get a name from a different sub-theme.
        if len(user_interests) == 1:
            return None
    return because_liked_name(
        tags,
        interest,
        liked,
        single_interest=len(user_interests) == 1,
    )


def _most_recent_same_sub(
    sub_theme: str,
    interest: str,
    liked: list[LikedCompany],
) -> LikedCompany | None:
    winner: LikedCompany | None = None
    for like in liked:
        if interest not in like.tags or clean_sub_theme(like.sub_theme) != sub_theme:
            continue
        if winner is None or _more_recent(like, winner):
            winner = like
    return winner


def _more_recent(challenger: LikedCompany, winner: LikedCompany) -> bool:
    if challenger.created_at != winner.created_at:
        if challenger.created_at is None:
            return False
        if winner.created_at is None:
            return True
        return challenger.created_at > winner.created_at
    return challenger.ticker < winner.ticker


def _upcoming_earnings(row: EarningsCalendar | None, now: datetime) -> bool:
    if row is None:
        return False
    report = _parse_ymd(row.report_date)
    if report is None:
        return False
    today = now.astimezone(NEW_YORK).date()
    if report < today or report > today + _EARNINGS_AHEAD:
        return False
    fetched = _aware_utc(row.fetched_at)
    if fetched is None:
        return False
    return now - _EARNINGS_FETCH <= fetched <= now + SKEW


def _news_points(company: Company, now: datetime) -> int:
    if not _real_headline(company.latest_news_headline):
        return 0
    if _news_is_fresh(company, now):
        return 2
    return 1


def _news_is_fresh(company: Company, now: datetime) -> bool:
    published = _published_at(company.latest_news_unix)
    if published is None:
        return False
    try:
        if published.astimezone(NEW_YORK).year < 1971:
            return False
    except (OverflowError, OSError, ValueError, TypeError):
        return False
    return now - _NEWS_FRESH <= published <= now + SKEW


def _notable_move(company: Company, now: datetime) -> bool:
    shown = price_for_display(company, now)
    if shown is None:
        return False
    _price, pct = shown
    if abs(pct) < _MOVE:
        return False
    quote_at = _aware_utc(company.latest_quote_at)
    if quote_at is None:
        return False
    try:
        quote_day = quote_at.astimezone(NEW_YORK).date()
    except (OverflowError, OSError, ValueError, TypeError):
        return False
    return quote_day == latest_trading_session_date(now)


def _real_headline(value: str | None) -> bool:
    if not isinstance(value, str):
        return False
    stripped = value.strip()
    if not stripped:
        return False
    return stripped not in {NO_RECENT_NEWS_SENTINEL, NO_RECENT_NEWS_MESSAGE}


def _published_at(value: float | None) -> datetime | None:
    if not _finite(value) or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    except (OverflowError, OSError, ValueError, TypeError):
        return None


def _parse_ymd(value: str | None):
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) < 10:
        return None
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _count_interest(swipes, interest: str) -> int:
    return sum(1 for swipe in swipes if interest in swipe.tags)


def _count_sub(swipes, sub_theme: str, interest: str) -> int:
    total = 0
    for swipe in swipes:
        if interest not in swipe.tags:
            continue
        if clean_sub_theme(swipe.sub_theme) == sub_theme:
            total += 1
    return total


def _tie_tokens(
    tickers: list[str],
    *,
    user_id: str | None,
    rng: random.Random | None,
    shuffle_seed: str | int | None,
) -> dict[str, bytes]:
    """One order key per ticker. Same inputs, same keys. Not alphabetical.

    rng wins, then shuffle_seed, then user_id, then a fixed default. The key
    depends on the ticker, not on which other tickers are in the deck, so
    dropping a card does not reshuffle the rest of an equal-score tier.
    """
    unique = list(dict.fromkeys(tickers))
    if rng is not None:
        chooser = random.Random()
        chooser.setstate(rng.getstate())
        drawn: dict[str, bytes] = {}
        for ticker in sorted(unique):
            drawn[ticker] = _rng_bytes(chooser)
        return drawn
    material = _tie_material(user_id, shuffle_seed)
    return {
        ticker: hashlib.sha256(f"{material}\0{ticker}".encode("utf-8")).digest()
        for ticker in unique
    }


def _tie_material(user_id: str | None, shuffle_seed: str | int | None) -> str:
    if shuffle_seed is not None:
        return f"seed:{shuffle_seed}"
    if user_id:
        return f"user:{user_id}"
    return f"user:{_DEFAULT_TIE_SEED}"


def _rng_bytes(chooser: random.Random) -> bytes:
    return chooser.randbytes(16)


def _clamp(value: int) -> int:
    return max(_AFFINITY_MIN, min(_AFFINITY_MAX, value))


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _as_utc(now: datetime | None) -> datetime:
    moment = now if now is not None else datetime.now(timezone.utc)
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _aware_utc(value: datetime | None) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    try:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    except (OverflowError, OSError, ValueError, TypeError):
        return None
