"""Hidden collaborative signals. Off unless FUND_COLLAB_SIGNALS is exactly \"1\".

Peer rows exist only in this file's database. Nothing here writes fund.db.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from sqlalchemy import event

from app.schemas import CardOut, HealthOut


def _interest_tickers(interest: str) -> set[str]:
    from app.interest_pills import GROUP_BY_SLUG

    path = Path(__file__).resolve().parents[1] / "app" / "seed" / "seed_companies.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    found = set()
    for row in payload["companies"]:
        legacy = any(item.get("interest") == interest for item in row.get("interests") or [])
        via_pill = any(GROUP_BY_SLUG.get(str(pill)) == interest for pill in row.get("interest_pills") or [])
        if legacy or via_pill:
            found.add(row["ticker"])
    return found


GAMING = _interest_tickers("gaming")
TRAVEL = _interest_tickers("travel")
MUSIC = _interest_tickers("music")
AUTO = _interest_tickers("automobile")

# Collaborative points are not a response field.
CARD_KEYS = {
    "ticker",
    "company_name",
    "short_name",
    "short_description",
    "current_price",
    "price_change_percent",
    "price_available",
    "latest_news_headline",
    "latest_news_summary",
    "latest_news_date",
    "news_date_label",
    "news_available",
    "news_status",
    "news_message",
    "latest_news_source",
    "latest_news_url",
    "latest_news_published_at",
    "quarterly_summary",
    "last_quarter_date",
    "quarter_label",
    "why_line",
    "interest",
    "logo_url",
    "because_liked",
    "how_they_make_money",
    "bull_case",
    "bear_case",
    "sparkline_points",
    "is_curated",
    "interest_pills",
    "matched_pills",
}

# R1 after a Tesla like, Rivian still on auto_ev: Rivian alone on top, then a tie.
R1_AFTER_TSLA = AUTO - {"TSLA"}
# Rivian's sub_theme cleared, so every remaining auto name ties.
BLANK_TIED = AUTO - {"TSLA"}
# Ford has a flat cached quote (+1 live) and Rivian's sub_theme is blank.
# Higher tiers come first. Order inside a tier is the per-user tie-break.
WEDGE_TIERS = {
    "zero": [{"F"}, AUTO - {"TSLA", "F"}],
    "plus_one": [{"F", "RIVN"}, AUTO - {"TSLA", "F", "RIVN"}],
    "plus_two": [{"RIVN"}, {"F"}, AUTO - {"TSLA", "F", "RIVN"}],
}
WEDGE_POINTS = {"zero": 0, "plus_one": 1, "plus_two": 2}


def _onboard(client, interests):
    response = client.post("/onboarding", json={"interests": interests})
    assert response.status_code == 200, response.text
    return response.json()["user_id"]


def _cards(client, user_id, limit=50):
    response = client.get("/cards", params={"user_id": user_id, "limit": limit})
    assert response.status_code == 200, response.text
    return response.json()["cards"]


def _tickers(client, user_id, limit=50):
    return [card["ticker"] for card in _cards(client, user_id, limit)]


def _body(client, user_id, limit=50):
    response = client.get("/cards", params={"user_id": user_id, "limit": limit})
    assert response.status_code == 200, response.text
    return response.content


def _like(client, user_id, ticker):
    response = client.post("/like", json={"user_id": user_id, "ticker": ticker})
    assert response.status_code == 200, response.text


def _dislike(client, user_id, ticker):
    response = client.post("/dislike", json={"user_id": user_id, "ticker": ticker})
    assert response.status_code == 200, response.text


def _set_flag(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("FUND_COLLAB_SIGNALS", raising=False)
    else:
        monkeypatch.setenv("FUND_COLLAB_SIGNALS", value)


def _blank_sub_theme(ticker):
    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    company = session.get(Company, ticker)
    assert company is not None
    company.sub_theme = "   "
    session.commit()
    session.close()


def _flat_quote(ticker):
    """A cached quote worth +1 live point and not a notable move."""
    from app.db import SessionLocal, utcnow
    from app.models import Company

    session = SessionLocal()
    company = session.get(Company, ticker)
    assert company is not None
    company.current_price = 10.0
    company.price_change_percent = 0.5
    company.latest_quote_at = utcnow()
    session.commit()
    session.close()


def _enable_live(monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "test-key")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "1")

    def boom(*_args, **_kwargs):
        raise AssertionError("network call during /cards")

    monkeypatch.setattr("urllib.request.urlopen", boom)


def _add_company(ticker, name, interests):
    from app.db import SessionLocal
    from app.models import Company, CompanyInterest

    session = SessionLocal()
    session.add(
        Company(
            ticker=ticker,
            company_name=name,
            short_name=name,
            short_description="Used only in tests.",
            quarterly_summary="A quiet quarter.",
            last_quarter_date="2026-03-31",
            status="active",
        )
    )
    session.flush()
    for interest in interests:
        session.add(
            CompanyInterest(
                ticker=ticker,
                interest=interest,
                why_line=f"WHY-{ticker}-{interest}",
            )
        )
    session.commit()
    session.close()


def _add_peers(rows):
    """rows are (likes, dislikes). Ids look like peer-0000 and exist only in this test database."""
    from app.db import SessionLocal, utcnow
    from app.models import Dislike, Like, User

    session = SessionLocal()
    now = utcnow()
    ids = []
    try:
        for index, _row in enumerate(rows):
            user_id = f"peer-{index:04d}"
            ids.append(user_id)
            session.add(User(id=user_id, created_at=now))
        session.flush()
        for user_id, (likes, dislikes) in zip(ids, rows):
            for ticker in dict.fromkeys(likes):
                session.add(Like(user_id=user_id, ticker=ticker, created_at=now))
            for ticker in dict.fromkeys(dislikes):
                session.add(Dislike(user_id=user_id, ticker=ticker, created_at=now))
        session.commit()
    finally:
        session.close()
    return ids


def _repeat(count, likes, dislikes=()):
    return [(likes, dislikes) for _ in range(count)]


def _score_map(user_id, interests, liked, candidates):
    from app.db import SessionLocal
    from app.models import CompanyInterest
    from app.services.collab import collab_scores

    session = SessionLocal()
    try:
        tags = {}
        for row in session.query(CompanyInterest).all():
            tags.setdefault(row.ticker, set()).add(row.interest)
        return collab_scores(
            session,
            user_id=user_id,
            user_interests=set(interests),
            liked_tickers=list(liked),
            tags_by_ticker=tags,
            candidate_tickers=set(candidates),
        )
    finally:
        session.close()


def _payloads(cards):
    return {card["ticker"]: card for card in cards}


def _assert_tiers(tickers, tiers):
    index = 0
    for tier in tiers:
        size = len(tier)
        assert set(tickers[index : index + size]) == set(tier)
        index += size
    assert index == len(tickers)


def _assert_no_consecutive_while_another_remains(cards):
    interests = [card["interest"] for card in cards]
    for index in range(1, len(interests)):
        if interests[index] != interests[index - 1]:
            continue
        assert set(interests[index - 1 :]) == {interests[index]}


def _assert_tied_with_flag_off(client, user_id, monkeypatch, expected):
    """A zero collab score leaves the per-user tie-break where the flag-off deck put it."""
    _set_flag(monkeypatch, None)
    off = _tickers(client, user_id)
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    on = _tickers(client, user_id)
    assert on == off
    assert set(on) == set(expected)
    assert on == _tickers(client, user_id)


class _PeerWatch:
    def __init__(self):
        self.calls = 0
        self.blobs = []
        self.stop = lambda: None


def _watch_peer_query(monkeypatch):
    """Count query_peer_signals calls and keep every SQL statement from /cards."""
    from app import db as dbmod
    import app.services.collab as collab

    watch = _PeerWatch()
    real = collab.query_peer_signals

    def wrapped(db, user_id):
        watch.calls += 1
        return real(db, user_id)

    def before(_conn, _cursor, statement, parameters, _context, _executemany):
        watch.blobs.append(f"{statement}\n{parameters!r}")

    monkeypatch.setattr(collab, "query_peer_signals", wrapped)
    event.listen(dbmod.ENGINE, "before_cursor_execute", before)

    def stop():
        event.remove(dbmod.ENGINE, "before_cursor_execute", before)

    watch.stop = stop
    return watch


def _assert_cards_unchanged(off_cards, on_cards):
    assert _payloads(off_cards) == _payloads(on_cards)
    for card in on_cards:
        assert set(card) == CARD_KEYS
        assert "collab_score" not in card
        assert "others_liked" not in card


# --- Flag ---------------------------------------------------------------------


def test_flag_is_exactly_the_string_one(monkeypatch):
    from app.services.collab import collab_signals_enabled

    for value in (None, "", "0", "true", "True", "yes", "2", "1 ", " 1", "01"):
        _set_flag(monkeypatch, value)
        assert collab_signals_enabled() is False
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    assert collab_signals_enabled() is True


def test_pair_points_follow_the_locked_thresholds():
    from app.services.collab import pair_collab_points

    assert pair_collab_points(2, 0, 2) == 0
    assert pair_collab_points(3, 3, 3) == 0
    assert pair_collab_points(4, 5, 10) == 0
    assert pair_collab_points(4, 4, 10) == 0
    assert pair_collab_points(5, 5, 10) == 0
    assert pair_collab_points(3, 0, 13) == 0
    assert pair_collab_points(3, 0, 12) == 1
    assert pair_collab_points(3, 0, 10) == 1
    assert pair_collab_points(4, 0, 10) == 1
    assert pair_collab_points(5, 0, 13) == 1
    assert pair_collab_points(5, 4, 12) == 2
    assert pair_collab_points(5, 0, 12) == 2
    assert pair_collab_points(6, 0, 15) == 2
    assert pair_collab_points(0, 0, 0) == 0


def test_active_seed_universe_is_the_locked_catalog():
    from app.services.collab import active_seed_tickers

    seeds = active_seed_tickers()
    assert GAMING | TRAVEL | MUSIC | AUTO <= seeds
    assert len(seeds) == 160


def test_flag_off_matches_r1_bytes_and_skips_the_peer_query(client, monkeypatch):
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    watch = _watch_peer_query(monkeypatch)
    try:
        baseline = _body(client, user_id)
        rivn_first = _tickers(client, user_id)
        assert rivn_first[0] == "RIVN"
        assert set(rivn_first) == R1_AFTER_TSLA
        _add_peers(_repeat(20, ("TSLA", "RIVN")))
        # Fixture inserts mention peer ids. The checks below cover /cards only.
        watch.blobs.clear()
        for flag in (None, "", "0", "true", "True", "yes", "2", "1 ", " 1"):
            _set_flag(monkeypatch, flag)
            assert _body(client, user_id) == baseline
        assert watch.calls == 0
        assert watch.blobs
        for blob in watch.blobs:
            folded = blob.casefold()
            assert "group by" not in folded
            assert "count(distinct" not in folded
            assert "peer-" not in folded
        assert b"collab_score" not in baseline
        assert b"others_liked" not in baseline

        before = watch.calls
        monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
        turned_on = _body(client, user_id)
        assert watch.calls == before + 1
        assert any("group by" in blob.casefold() for blob in watch.blobs)
        # Rivian is already first under R1, so +2 does not move it. The query ran.
        assert turned_on == baseline
        scores = _score_map(user_id, ["automobile"], ["TSLA"], AUTO - {"TSLA"})
        assert scores.get("RIVN", 0) == 2
        assert all(ticker == "RIVN" or value == 0 for ticker, value in scores.items())
    finally:
        watch.stop()


# --- Thresholds ---------------------------------------------------------------


def test_nine_qualifying_peers_score_zero(client, monkeypatch):
    _blank_sub_theme("RIVN")
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    _add_peers(_repeat(9, ("TSLA", "RIVN")))
    _assert_tied_with_flag_off(client, user_id, monkeypatch, BLANK_TIED)
    scores = _score_map(user_id, ["automobile"], ["TSLA"], AUTO - {"TSLA"})
    assert scores == {}


def test_single_like_users_do_not_fill_the_pool(client, monkeypatch):
    _blank_sub_theme("RIVN")
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    # Nine real co-likers would be +2 if the fifteen single-like users counted.
    _add_peers(_repeat(9, ("TSLA", "RIVN")) + _repeat(15, ("NVDA",)))
    _assert_tied_with_flag_off(client, user_id, monkeypatch, BLANK_TIED)
    scores = _score_map(user_id, ["automobile"], ["TSLA"], AUTO - {"TSLA"})
    assert scores == {}


def test_two_co_likes_at_a_perfect_rate_still_score_zero(client, monkeypatch):
    _blank_sub_theme("RIVN")
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    # Eight peers qualify without liking Tesla, so total_L is 2 and the rate is 1.
    _add_peers(_repeat(2, ("TSLA", "RIVN")) + _repeat(8, ("NVDA", "AMD")))
    _assert_tied_with_flag_off(client, user_id, monkeypatch, BLANK_TIED)
    assert _score_map(user_id, ["automobile"], ["TSLA"], ["RIVN"]) == {}


@pytest.mark.parametrize("co_dislikes", [5, 4])
def test_co_likes_must_be_greater_than_co_dislikes(client, monkeypatch, co_dislikes):
    _blank_sub_theme("RIVN")
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    neutrals = 10 - 4 - co_dislikes
    _add_peers(
        _repeat(4, ("TSLA", "RIVN"))
        + _repeat(co_dislikes, ("TSLA", "NVDA"), ("RIVN",))
        + _repeat(neutrals, ("TSLA", "NVDA"))
    )
    _assert_tied_with_flag_off(client, user_id, monkeypatch, BLANK_TIED)
    assert _score_map(user_id, ["automobile"], ["TSLA"], ["RIVN", "F"]) == {}


@pytest.mark.parametrize(
    ("co_likes", "total_l", "kind"),
    [
        (3, 10, "plus_one"),
        (3, 12, "plus_one"),
        (3, 13, "zero"),
        (5, 13, "plus_one"),
        (5, 12, "plus_two"),
        (6, 15, "plus_two"),
        (4, 10, "plus_one"),
        (2, 10, "zero"),
    ],
)
def test_rate_rules_lift_rivn_by_a_fixed_step(client, monkeypatch, co_likes, total_l, kind):
    _blank_sub_theme("RIVN")
    _flat_quote("F")
    _enable_live(monkeypatch)
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    rows = []
    for index in range(total_l):
        if index < co_likes:
            rows.append((("TSLA", "RIVN"), ()))
        else:
            rows.append((("TSLA", "NVDA"), ()))
    _add_peers(rows)

    _set_flag(monkeypatch, None)
    off = _cards(client, user_id)
    _assert_tiers([card["ticker"] for card in off], WEDGE_TIERS["zero"])

    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    on = _cards(client, user_id)
    again = _cards(client, user_id)
    _assert_tiers([card["ticker"] for card in on], WEDGE_TIERS[kind])
    assert on == again
    if kind == "zero":
        assert [card["ticker"] for card in on] == [card["ticker"] for card in off]
    elif kind == "plus_two":
        assert [card["ticker"] for card in on] != [card["ticker"] for card in off]
    _assert_cards_unchanged(off, on)
    scores = _score_map(user_id, ["automobile"], ["TSLA"], AUTO - {"TSLA"})
    assert scores.get("RIVN", 0) == WEDGE_POINTS[kind]
    assert all(ticker == "RIVN" or value == 0 for ticker, value in scores.items())


def test_plus_two_beats_a_tied_plus_one_pair(client, monkeypatch):
    _blank_sub_theme("RIVN")
    _flat_quote("F")
    _enable_live(monkeypatch)
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    # 12 liked Tesla. 5 also liked Rivian (+2). 3 also liked Toyota (+1). Ford's live +1 ties Toyota.
    rows = []
    for index in range(12):
        likes = ["TSLA", "NVDA"]
        if index < 5:
            likes.append("RIVN")
        if index < 3:
            likes.append("TM")
        rows.append((tuple(likes), ()))
    _add_peers(rows)
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    # Rivian is +2. Ford's live +1 ties Toyota's +1. The rest stay behind that pair.
    _assert_tiers(
        _tickers(client, user_id),
        [{"RIVN"}, {"F", "TM"}, AUTO - {"TSLA", "RIVN", "F", "TM"}],
    )
    scores = _score_map(user_id, ["automobile"], ["TSLA"], ["RIVN", "TM", "F", "APTV"])
    assert scores.get("RIVN", 0) == 2
    assert scores.get("TM", 0) == 1
    assert scores.get("F", 0) == 0
    assert scores.get("APTV", 0) == 0


def test_tied_plus_one_candidates_share_one_tier(client, monkeypatch):
    _blank_sub_theme("RIVN")
    _flat_quote("F")
    _enable_live(monkeypatch)
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    rows = []
    for index in range(10):
        likes = ["TSLA", "NVDA"]
        if index < 3:
            likes.extend(["RIVN", "TM"])
        rows.append((tuple(likes), ()))
    _add_peers(rows)
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    # Ford, Rivian, and Toyota tie at 4. Their order is the per-user tie-break.
    _assert_tiers(
        _tickers(client, user_id),
        [{"F", "RIVN", "TM"}, AUTO - {"TSLA", "F", "RIVN", "TM"}],
    )
    scores = _score_map(user_id, ["automobile"], ["TSLA"], ["RIVN", "TM", "F"])
    assert scores.get("RIVN", 0) == 1
    assert scores.get("TM", 0) == 1
    assert scores.get("F", 0) == 0


def test_strongest_same_interest_pair_wins(client, monkeypatch):
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    _like(client, user_id, "GM")
    # (TSLA, RIVN) is +1. (GM, RIVN) is +2. The lift is 2, not 1 and not 3.
    _add_peers(_repeat(12, ("TSLA", "NVDA")))
    from app.db import SessionLocal, utcnow
    from app.models import Like, User

    session = SessionLocal()
    now = utcnow()
    try:
        # The twelve peers above like TSLA+NVDA only. Add Rivian to the first three, then five GM peers.
        peers = [row[0] for row in session.query(User.id).filter(User.id.like("peer-%")).all()]
        peers.sort()
        for peer_id in peers[:3]:
            session.add(Like(user_id=peer_id, ticker="RIVN", created_at=now))
        for index in range(5):
            peer_id = f"peer-gm-{index}"
            session.add(User(id=peer_id, created_at=now))
            session.flush()
            for ticker in ("GM", "RIVN", "NVDA"):
                session.add(Like(user_id=peer_id, ticker=ticker, created_at=now))
        session.commit()
    finally:
        session.close()

    scores = _score_map(user_id, ["automobile"], ["TSLA", "GM"], ["RIVN", "F", "TM"])
    assert scores.get("RIVN", 0) == 2
    assert scores.get("F", 0) == 0


def test_two_plus_one_pairs_do_not_add(client, monkeypatch):
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    _like(client, user_id, "GM")
    rows = []
    for index in range(12):
        likes = ["TSLA", "NVDA"]
        if index < 3:
            likes.append("RIVN")
        rows.append((tuple(likes), ()))
    for index in range(10):
        likes = ["GM", "AMD"]
        if index < 3:
            likes.append("RIVN")
        rows.append((tuple(likes), ()))
    _add_peers(rows)
    # Each anchor is +1. The card gets +1, not +2.
    scores = _score_map(user_id, ["automobile"], ["TSLA", "GM"], ["RIVN"])
    assert scores.get("RIVN", 0) == 1


def test_diversity_pass_still_runs_after_the_lift(client, monkeypatch):
    _blank_sub_theme("RIVN")
    user_id = _onboard(client, ["automobile", "gaming"])
    _like(client, user_id, "TSLA")
    rows = []
    for index in range(12):
        likes = ["TSLA", "NVDA"]
        if index < 5:
            likes.append("RIVN")
        rows.append((tuple(likes), ()))
    _add_peers(rows)

    _set_flag(monkeypatch, None)
    off = _cards(client, user_id)
    assert off[0]["interest"] == "automobile"
    assert off[1]["interest"] == "gaming"
    _assert_no_consecutive_while_another_remains(off)

    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    on = _cards(client, user_id)
    assert on[0]["ticker"] == "RIVN"
    assert on[1]["interest"] == "gaming"
    assert on[2]["interest"] == "automobile"
    _assert_cards_unchanged(off, on)
    _assert_no_consecutive_while_another_remains(on)
    # limit is applied after mixing, so the short page is the deck prefix.
    assert _tickers(client, user_id, limit=3) == [card["ticker"] for card in on][:3]
    assert _score_map(user_id, ["automobile", "gaming"], ["TSLA"], {"RIVN", "NVDA"}).get("NVDA", 0) == 0
    assert _score_map(user_id, ["automobile", "gaming"], ["TSLA"], {"RIVN"}).get("RIVN", 0) == 2


# --- Scope, self, and the response --------------------------------------------


def test_cross_interest_pairs_do_not_boost_or_surface_outsiders(client, monkeypatch):
    _add_company("ZZTOP", "Outside Co", ["music"])
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    user_id = _onboard(client, ["gaming", "automobile"])
    _like(client, user_id, "TSLA")
    before = _cards(client, user_id)
    _add_peers(_repeat(12, ("TSLA", "NVDA", "ZZTOP")))
    after = _cards(client, user_id)
    assert after == before
    tickers = [card["ticker"] for card in after]
    assert tickers[0] == "RIVN"
    assert "NVDA" in tickers
    assert "ZZTOP" not in tickers
    assert set(tickers) == (GAMING | AUTO) - {"TSLA"}
    _assert_no_consecutive_while_another_remains(after)
    assert _score_map(user_id, ["gaming", "automobile"], ["TSLA"], {"NVDA", "RIVN", "ZZTOP"}) == {}

    auto_only = _onboard(client, ["automobile"])
    _like(client, auto_only, "TSLA")
    auto_cards = _cards(client, auto_only)
    auto_tickers = [card["ticker"] for card in auto_cards]
    assert auto_tickers[0] == "RIVN"
    assert set(auto_tickers) == R1_AFTER_TSLA
    assert "NVDA" not in {card["ticker"] for card in auto_cards}
    assert "ZZTOP" not in {card["ticker"] for card in auto_cards}


def test_non_seed_tickers_are_not_anchors_or_candidates(client, monkeypatch):
    _add_company("FAKE", "Fake Motors", ["automobile"])
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    _add_peers(_repeat(12, ("TSLA", "FAKE", "RIVN")))

    seeded = _onboard(client, ["automobile"])
    _like(client, seeded, "TSLA")
    # Fake Motors shares Automobile, but it is not one of the seed tickers, so it is not lifted.
    seeded_tickers = _tickers(client, seeded)
    assert seeded_tickers[0] == "RIVN"
    assert set(seeded_tickers) == (AUTO - {"TSLA"}) | {"FAKE"}
    assert _score_map(seeded, ["automobile"], ["TSLA"], {"FAKE", "RIVN"}).get("FAKE", 0) == 0
    assert _score_map(seeded, ["automobile"], ["TSLA"], {"RIVN"}).get("RIVN", 0) == 2

    outsider = _onboard(client, ["automobile"])
    _like(client, outsider, "FAKE")
    # A like of a non-seed does not anchor Rivian, even when every peer liked both.
    assert set(_tickers(client, outsider)) == AUTO
    assert _score_map(outsider, ["automobile"], ["FAKE"], {"RIVN", "TSLA"}) == {}


def test_requesting_user_does_not_fill_the_pool(client, monkeypatch):
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    _like(client, user_id, "GM")
    _add_peers(_repeat(9, ("TSLA", "RIVN")))
    _set_flag(monkeypatch, None)
    off = _cards(client, user_id)
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    on = _cards(client, user_id)
    # Nine others plus this user (Tesla and GM) is still under 10. Rivian stays tied with Ford.
    _assert_tiers(
        [card["ticker"] for card in on],
        [{"F", "RACE", "RIVN", "TM"}, AUTO - {"TSLA", "GM", "F", "RACE", "RIVN", "TM"}],
    )
    assert on == off
    assert _score_map(user_id, ["automobile"], ["TSLA", "GM"], ["RIVN"]) == {}


def test_requesting_user_likes_are_not_peer_counts(client, monkeypatch):
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    _like(client, user_id, "RIVN")
    # Two peers liked both. Counting this user's Rivian like would make co_likes 3 and a +1.
    _add_peers(_repeat(2, ("TSLA", "RIVN")) + _repeat(8, ("TSLA", "NVDA")))
    hidden = _score_map(user_id, ["automobile"], ["TSLA", "RIVN"], ["RIVN", "F"])
    assert hidden.get("RIVN", 0) == 0
    assert "RIVN" not in _tickers(client, user_id)


def test_disliked_ticker_stays_hidden_when_peers_would_boost_it(client, monkeypatch):
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    _dislike(client, user_id, "RIVN")
    _add_peers(
        _repeat(3, ("TSLA", "RIVN"))
        + _repeat(2, ("TSLA", "NVDA"), ("RIVN",))
        + _repeat(5, ("TSLA", "AMD"))
    )
    # The pair itself is +1 if this user's dislike is ignored. The card still never appears.
    assert _score_map(user_id, ["automobile"], ["TSLA"], ["RIVN", "F"]).get("RIVN", 0) == 1
    _set_flag(monkeypatch, None)
    hidden_off = _tickers(client, user_id)
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    hidden_on = _tickers(client, user_id)
    assert hidden_on == hidden_off
    assert set(hidden_on) == AUTO - {"TSLA", "RIVN"}
    assert "RIVN" not in hidden_on


def test_no_new_fields_on_cards_health_or_matches(client, monkeypatch, caplog):
    monkeypatch.setenv("FUND_COLLAB_SIGNALS", "1")
    user_id = _onboard(client, ["automobile"])
    _like(client, user_id, "TSLA")
    peer_ids = _add_peers(_repeat(12, ("TSLA", "RIVN")))
    with caplog.at_level(logging.DEBUG):
        cards = client.get("/cards", params={"user_id": user_id, "limit": 50})
        health = client.get("/health")
        matches = client.get("/matches", params={"user_id": user_id})
    assert cards.status_code == 200
    assert health.status_code == 200
    assert matches.status_code == 200
    assert set(CardOut.model_fields) == CARD_KEYS
    assert set(HealthOut.model_fields) == {
        "status",
        "database",
        "db_backend",
        "companies_seeded",
        "finnhub_configured",
        "finnhub",
        "background_refresh_enabled",
    }
    assert set(health.json()) == set(HealthOut.model_fields)
    assert health.json()["status"] == "ok"
    assert health.json()["finnhub_configured"] is False
    assert health.json()["finnhub"] == "off"
    assert health.json()["background_refresh_enabled"] is False
    for card in cards.json()["cards"]:
        assert set(card) == CARD_KEYS
    for match in matches.json()["matches"]:
        assert set(match) == CARD_KEYS | {"matched_at", "liked_price", "pct_since_liked"}
        assert match["ticker"] == "TSLA"
    logged = "\n".join(record.getMessage() for record in caplog.records)
    blob = cards.text + health.text + matches.text + logged
    for peer_id in peer_ids:
        assert peer_id not in blob
    for leaked in ("collab_score", "others_liked", "co_likes", "co_like_rate", "qualifying_peers"):
        assert leaked not in blob
    rivn = next(card for card in cards.json()["cards"] if card["ticker"] == "RIVN")
    assert rivn["because_liked"] == "Tesla"
    assert rivn["why_line"].startswith("You picked Automobile")
    assert rivn["interest"] == "automobile"
