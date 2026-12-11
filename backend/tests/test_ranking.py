"""R1 ranking: swipe score, cached live score, sub_theme, and the diversity pass.

Live points are read from the database. These tests never call Finnhub or SEC.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.schemas import CardOut
from app.services.news import NO_RECENT_NEWS_MESSAGE, NO_RECENT_NEWS_SENTINEL

GAMING = {"NVDA", "AMD", "RBLX", "TTWO", "NTES", "U", "MSFT", "SONY"}
TRAVEL = {"BKNG", "ABNB", "MAR", "HLT", "DAL", "LUV", "EXPE", "UBER"}
MUSIC = {"LYV", "SPOT", "WMG", "AAPL", "AMZN", "SIRI", "SPHR"}
AUTO = {"TSLA", "TM", "F", "GM", "RIVN", "RACE", "APTV", "BWA"}

SUB_THEME = {
    "NVDA": "gaming_chips",
    "AMD": "gaming_chips",
    "RBLX": "gaming_studios",
    "TTWO": "gaming_studios",
    "NTES": "gaming_studios",
    "U": "gaming_studios",
    "MSFT": "gaming_platforms",
    "SONY": "gaming_platforms",
    "BKNG": "travel_booking",
    "ABNB": "travel_booking",
    "EXPE": "travel_booking",
    "MAR": "travel_hotels",
    "HLT": "travel_hotels",
    "DAL": "travel_transport",
    "LUV": "travel_transport",
    "UBER": "travel_transport",
    "LYV": "music_live",
    "SPHR": "music_live",
    "SPOT": "music_streaming_labels",
    "SIRI": "music_streaming_labels",
    "WMG": "music_streaming_labels",
    "AAPL": "music_tech",
    "AMZN": "music_tech",
    "TSLA": "auto_ev",
    "RIVN": "auto_ev",
    "TM": "auto_carmakers",
    "F": "auto_carmakers",
    "GM": "auto_carmakers",
    "RACE": "auto_carmakers",
    "APTV": "auto_parts",
    "BWA": "auto_parts",
}
THEME_INTEREST = {
    "gaming_chips": "gaming",
    "gaming_studios": "gaming",
    "gaming_platforms": "gaming",
    "travel_booking": "travel",
    "travel_hotels": "travel",
    "travel_transport": "travel",
    "music_live": "music",
    "music_streaming_labels": "music",
    "music_tech": "music",
    "auto_ev": "automobile",
    "auto_carmakers": "automobile",
    "auto_parts": "automobile",
}

# Public card keys. rank_score and sub_theme stay off the response.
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
}

NY = ZoneInfo("America/New_York")
# Friday 11 Dec 2026, 14:00 ET. After the open, so the session date is today.
FIXED_NOW = datetime(2026, 12, 11, 19, 0, tzinfo=timezone.utc)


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


def _deactivate(tickers):
    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    for company in session.query(Company).filter(Company.ticker.in_(list(tickers))).all():
        company.status = "inactive"
    session.commit()
    session.close()


def _add_company(ticker, name, interests, sub_theme=None, short_name=None, **fields):
    from app.db import SessionLocal
    from app.models import Company, CompanyInterest

    session = SessionLocal()
    session.add(
        Company(
            ticker=ticker,
            company_name=name,
            short_name=short_name if short_name is not None else name,
            sub_theme=sub_theme,
            short_description="Used only in tests.",
            quarterly_summary="A quiet quarter.",
            last_quarter_date="2026-03-31",
            status="active",
            **fields,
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


def _stamp(model, user_id, ticker, when):
    from app.db import SessionLocal

    session = SessionLocal()
    row = session.get(model, (user_id, ticker))
    assert row is not None
    row.created_at = when
    session.commit()
    session.close()


def _session_quote(now=None):
    """A naive UTC quote that falls on the latest New York session for `now`."""
    from app.services.ranking import latest_trading_session_date

    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    else:
        moment = moment.astimezone(timezone.utc)
    session_day = latest_trading_session_date(moment)
    local_now = moment.astimezone(NY)
    if local_now.date() == session_day:
        stamp = moment - timedelta(seconds=30)
        if stamp.astimezone(NY).date() != session_day:
            stamp = moment
        return stamp.replace(tzinfo=None)
    local = datetime(session_day.year, session_day.month, session_day.day, 16, 0, tzinfo=NY)
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def _assert_no_third_while_another_remains(cards):
    """A run of 3 is allowed only once every later card is that same interest."""
    for index in range(2, len(cards)):
        interest = cards[index]["interest"]
        if cards[index - 1]["interest"] != interest or cards[index - 2]["interest"] != interest:
            continue
        rest = {card["interest"] for card in cards[index:]}
        assert rest == {interest}


def _company(**fields):
    from app.models import Company

    payload = {"ticker": "X", "company_name": "X"}
    payload.update(fields)
    return Company(**payload)


def _earnings(ticker, report_date, fetched_at):
    from app.models import EarningsCalendar

    return EarningsCalendar(ticker=ticker, report_date=report_date, fetched_at=fetched_at)


# --- Cold start -----------------------------------------------------------------


def test_one_interest_cold_start_is_alphabetical(client):
    gaming = _onboard(client, ["gaming"])
    travel = _onboard(client, ["travel"])
    music = _onboard(client, ["music"])
    auto = _onboard(client, ["automobile"])
    assert _tickers(client, gaming) == ["AMD", "MSFT", "NTES", "NVDA", "RBLX", "SONY", "TTWO", "U"]
    assert _tickers(client, travel) == sorted(TRAVEL)
    assert _tickers(client, music) == ["AAPL", "AMZN", "LYV", "SIRI", "SPHR", "SPOT", "WMG"]
    assert _tickers(client, auto) == ["APTV", "BWA", "F", "GM", "RACE", "RIVN", "TM", "TSLA"]
    for user_id in (gaming, travel, music, auto):
        cards = _cards(client, user_id)
        assert cards == _cards(client, user_id)
        for card in cards:
            assert card["because_liked"] is None


def test_two_interest_cold_start_interleaves_deterministically(client):
    user_id = _onboard(client, ["gaming", "travel"])
    first = _cards(client, user_id)
    assert _tickers(client, user_id) == [
        "ABNB",
        "AMD",
        "BKNG",
        "DAL",
        "MSFT",
        "EXPE",
        "HLT",
        "NTES",
        "LUV",
        "MAR",
        "NVDA",
        "RBLX",
        "UBER",
        "SONY",
        "TTWO",
        "U",
    ]
    assert first == _cards(client, user_id)
    assert {card["ticker"] for card in first} == GAMING | TRAVEL
    assert {card["interest"] for card in first} == {"gaming", "travel"}
    for card in first:
        assert card["because_liked"] is None
    _assert_no_third_while_another_remains(first)
    # limit is applied after the diversity pass, so the fifth card is MSFT
    # (pulled forward) rather than the fifth alphabetical ticker EXPE.
    assert _tickers(client, user_id, limit=5) == ["ABNB", "AMD", "BKNG", "DAL", "MSFT"]


# --- Passes reduce rank ----------------------------------------------------------


def test_passes_rank_travel_above_gaming_and_clear_because_liked(client):
    user_id = _onboard(client, ["gaming", "travel"])
    assert client.post("/like", json={"user_id": user_id, "ticker": "NVDA"}).status_code == 200
    for ticker in ("AMD", "RBLX", "MSFT"):
        assert client.post("/dislike", json={"user_id": user_id, "ticker": ticker}).status_code == 200

    cards = _cards(client, user_id)
    tickers = [card["ticker"] for card in cards]
    assert "NVDA" not in tickers
    assert "AMD" not in tickers
    assert "RBLX" not in tickers
    assert "MSFT" not in tickers
    for card in cards:
        if card["interest"] == "gaming":
            assert card["because_liked"] is None
    # Full decks still run the diversity pass, so a lower Gaming card can be
    # inserted to break a Travel run. The first card is still the best Travel name.
    assert cards[0]["ticker"] == "ABNB"
    assert cards[0]["interest"] == "travel"
    assert tickers == [
        "ABNB",
        "BKNG",
        "NTES",
        "DAL",
        "EXPE",
        "SONY",
        "HLT",
        "LUV",
        "TTWO",
        "MAR",
        "UBER",
        "U",
    ]

    # Two Travel names cannot form a run of three, so the feed order is the
    # score order: every Travel card, then every remaining Gaming card.
    _deactivate(TRAVEL - {"ABNB", "BKNG"})
    assert _tickers(client, user_id) == ["ABNB", "BKNG", "NTES", "SONY", "TTWO", "U"]
    trimmed = _cards(client, user_id)
    assert [card["interest"] for card in trimmed] == ["travel", "travel", "gaming", "gaming", "gaming", "gaming"]
    for card in trimmed:
        if card["interest"] == "gaming":
            assert card["because_liked"] is None


# --- Last-swipe nudge ------------------------------------------------------------


def test_last_swipe_nudge_and_like_wins_a_timestamp_tie(client):
    from app.models import Dislike, Like

    _deactivate(GAMING | TRAVEL | MUSIC | AUTO)
    _add_company("ZGAM", "Zed Gaming", ["gaming"])
    _add_company("ATRA", "Alpha Travel", ["travel"])
    _add_company("ZLIK", "Liked Gaming", ["gaming"])
    _add_company("TLIK", "Liked Travel", ["travel"])

    user_id = _onboard(client, ["gaming", "travel"])
    assert client.post("/like", json={"user_id": user_id, "ticker": "ZLIK"}).status_code == 200
    assert client.post("/like", json={"user_id": user_id, "ticker": "TLIK"}).status_code == 200
    early = datetime(2026, 1, 1, 0, 0, 0)
    later = datetime(2026, 6, 1, 0, 0, 0)
    _stamp(Like, user_id, "ZLIK", early)
    _stamp(Like, user_id, "TLIK", later)
    # Latest swipe is a Travel like: +1 there, so ATRA beats ZGAM despite A-Z.
    assert _tickers(client, user_id) == ["ATRA", "ZGAM"]

    _stamp(Like, user_id, "ZLIK", later)
    _stamp(Like, user_id, "TLIK", early)
    assert _tickers(client, user_id) == ["ZGAM", "ATRA"]

    # Same timestamp, two interests: the tie is not one interest, so the nudge is 0.
    _stamp(Like, user_id, "ZLIK", early)
    _stamp(Like, user_id, "TLIK", early)
    assert _tickers(client, user_id) == ["ATRA", "ZGAM"]

    # A like and a dislike at the same time, and no Travel like to split the tie.
    _deactivate({"TLIK"})
    _add_company("GDIS", "Passed Gaming", ["gaming"])
    tie = _onboard(client, ["gaming", "travel"])
    assert client.post("/like", json={"user_id": tie, "ticker": "ZLIK"}).status_code == 200
    assert client.post("/dislike", json={"user_id": tie, "ticker": "GDIS"}).status_code == 200
    _stamp(Like, tie, "ZLIK", early)
    _stamp(Dislike, tie, "GDIS", early)
    # The like wins, so ZGAM is +1 and ranks ahead of ATRA.
    assert _tickers(client, tie) == ["ZGAM", "ATRA"]
    # The pass is now the latest swipe: -1, and the two cards tie at 0. A-Z puts ATRA first.
    _stamp(Dislike, tie, "GDIS", later)
    assert _tickers(client, tie) == ["ATRA", "ZGAM"]


def test_last_swipe_helpers_break_ties_without_the_feed():
    from app.services.cards import DislikedCompany, LikedCompany
    from app.services.ranking import interest_affinity, last_swipe_nudge, sub_theme_affinity

    def like(ticker, when, interests, sub_theme=None):
        return LikedCompany(ticker, ticker, when, frozenset(interests), sub_theme)

    def dislike(ticker, when, interests, sub_theme=None):
        return DislikedCompany(ticker, when, frozenset(interests), sub_theme)

    same = datetime(2026, 4, 1, 12, 0, 0)
    likes = [like("NVDA", same, ["gaming"], "gaming_chips"), like("BKNG", same, ["travel"])]
    assert last_swipe_nudge("gaming", likes, []) == 0
    assert last_swipe_nudge("travel", likes, []) == 0
    # Like wins over a dislike that shares the timestamp.
    dislikes = [dislike("AMD", same, ["gaming"], "gaming_chips")]
    assert last_swipe_nudge("gaming", likes[:1], dislikes) == 1
    assert last_swipe_nudge("travel", likes[:1], dislikes) == 0
    # Missing timestamps do not invent a nudge.
    assert last_swipe_nudge("gaming", [like("NVDA", None, ["gaming"])], []) == 0

    many_likes = [like(f"G{i}", same, ["gaming"]) for i in range(10)]
    many_passes = [dislike(f"D{i}", same, ["gaming"]) for i in range(10)]
    assert interest_affinity("gaming", many_likes, []) == 6
    assert interest_affinity("gaming", [], many_passes) == -4
    assert sub_theme_affinity("gaming_chips", "gaming", many_likes, []) == 0
    chips = [like("NVDA", same, ["gaming"], "gaming_chips")] * 5
    assert sub_theme_affinity("gaming_chips", "gaming", chips, []) == 6
    passed = [dislike("AMD", same, ["gaming"], "gaming_chips")] * 5
    assert sub_theme_affinity("gaming_chips", "gaming", [], passed) == -4
    assert sub_theme_affinity(None, "gaming", chips, []) == 0
    assert sub_theme_affinity("  ", "gaming", chips, []) == 0
    # A like in another interest does not count, even with the same sub_theme string.
    foreign = [like("ZZ", same, ["music"], "gaming_chips")]
    assert sub_theme_affinity("gaming_chips", "gaming", foreign, []) == 0


# --- Live signals ----------------------------------------------------------------


def test_live_score_rules_use_new_york_and_ignore_live_off():
    from app.services.catalysts import SKEW
    from app.services.ranking import SKEW as ranking_skew
    from app.services.ranking import live_score, price_for_display

    assert ranking_skew is SKEW
    now = FIXED_NOW
    quote = datetime(2026, 12, 11, 18, 0)  # 13:00 ET the same Friday
    up = _company(current_price=10, price_change_percent=3.0, latest_quote_at=quote)
    down = _company(current_price=10, price_change_percent=-3.0, latest_quote_at=quote)
    flat = _company(current_price=10, price_change_percent=1.99, latest_quote_at=quote)
    edge = _company(current_price=10, price_change_percent=2.0, latest_quote_at=quote)
    old = _company(current_price=10, price_change_percent=5.0, latest_quote_at=datetime(2020, 6, 3, 20, 0))
    future = _company(
        current_price=10,
        price_change_percent=9.0,
        latest_quote_at=(now + timedelta(minutes=6)).replace(tzinfo=None),
    )
    barely = _company(
        current_price=10,
        price_change_percent=9.0,
        latest_quote_at=(now + SKEW).replace(tzinfo=None),
    )
    epoch = _company(current_price=10, price_change_percent=9.0, latest_quote_at=datetime(1970, 6, 1))
    bad = _company(current_price=0, price_change_percent=9.0, latest_quote_at=quote)
    missing = _company(current_price=10, price_change_percent=None, latest_quote_at=quote)

    assert price_for_display(up, now) == (10.0, 3.0)
    assert price_for_display(future, now) is None
    assert price_for_display(epoch, now) is None
    assert price_for_display(bad, now) is None
    assert price_for_display(missing, now) is None
    assert price_for_display(barely, now) is not None
    # Up and down are the same boost. 1.99 is price-only. An older session is price-only.
    assert live_score(up, None, now, live_on=True) == live_score(down, None, now, live_on=True) == 3
    assert live_score(edge, None, now, live_on=True) == 3
    assert live_score(flat, None, now, live_on=True) == 1
    assert live_score(old, None, now, live_on=True) == 1
    assert live_score(future, None, now, live_on=True) == 0
    assert live_score(epoch, None, now, live_on=True) == 0
    assert live_score(up, None, now, live_on=False) == 0

    fresh = _company(
        latest_news_headline="A real headline",
        latest_news_unix=(now - timedelta(hours=48)).timestamp(),
    )
    older = _company(
        latest_news_headline="A real headline",
        latest_news_unix=(now - timedelta(hours=48, seconds=1)).timestamp(),
    )
    missing_unix = _company(latest_news_headline="A real headline", latest_news_unix=None)
    sentinel = _company(latest_news_headline=NO_RECENT_NEWS_SENTINEL, latest_news_unix=now.timestamp())
    message = _company(latest_news_headline=NO_RECENT_NEWS_MESSAGE)
    blank = _company(latest_news_headline="   ")
    ancient = _company(latest_news_headline="A real headline", latest_news_unix=1)
    assert live_score(fresh, None, now, live_on=True) == 2
    assert live_score(older, None, now, live_on=True) == 1
    assert live_score(missing_unix, None, now, live_on=True) == 1
    assert live_score(sentinel, None, now, live_on=True) == 0
    assert live_score(message, None, now, live_on=True) == 0
    assert live_score(blank, None, now, live_on=True) == 0
    assert live_score(ancient, None, now, live_on=True) == 1

    today = now.astimezone(NY).date()
    fetched = now.replace(tzinfo=None)
    upcoming = _earnings("X", (today + timedelta(days=3)).isoformat(), fetched)
    edge_day = _earnings("X", (today + timedelta(days=7)).isoformat(), fetched)
    too_far = _earnings("X", (today + timedelta(days=8)).isoformat(), fetched)
    yesterday = _earnings("X", (today - timedelta(days=1)).isoformat(), fetched)
    stale_fetch = _earnings("X", today.isoformat(), (now - timedelta(days=2, seconds=1)).replace(tzinfo=None))
    exact_fetch = _earnings("X", today.isoformat(), (now - timedelta(days=2)).replace(tzinfo=None))
    future_fetch = _earnings("X", today.isoformat(), (now + timedelta(minutes=6)).replace(tzinfo=None))
    bad_date = _earnings("X", "next week", fetched)
    assert live_score(_company(), upcoming, now, live_on=True) == 3
    assert live_score(_company(), edge_day, now, live_on=True) == 3
    assert live_score(_company(), too_far, now, live_on=True) == 0
    assert live_score(_company(), yesterday, now, live_on=True) == 0
    assert live_score(_company(), exact_fetch, now, live_on=True) == 3
    assert live_score(_company(), stale_fetch, now, live_on=True) == 0
    assert live_score(_company(), future_fetch, now, live_on=True) == 0
    assert live_score(_company(), bad_date, now, live_on=True) == 0
    # Every signal at once is capped at 8: 3 + 2 + 1 + 2.
    loaded = _company(
        current_price=10,
        price_change_percent=-3.0,
        latest_quote_at=quote,
        latest_news_headline="A real headline",
        latest_news_unix=(now - timedelta(hours=1)).timestamp(),
    )
    assert live_score(loaded, upcoming, now, live_on=True) == 8
    assert live_score(loaded, upcoming, now, live_on=False) == 0


def test_trading_session_follows_new_york_not_the_process_zone():
    from app.services.ranking import latest_trading_session_date

    def at(day, hour, minute):
        return datetime(2026, 12, day, hour, minute, tzinfo=NY)

    # Saturday and Sunday both use Friday 11 Dec.
    assert latest_trading_session_date(at(12, 15, 0)) == datetime(2026, 12, 11).date()
    assert latest_trading_session_date(at(13, 8, 0)) == datetime(2026, 12, 11).date()
    # Monday before 9:30 uses Friday. 9:30 uses Monday.
    assert latest_trading_session_date(at(14, 9, 29)) == datetime(2026, 12, 11).date()
    assert latest_trading_session_date(at(14, 9, 30)) == datetime(2026, 12, 14).date()
    # Wednesday before the open uses Tuesday.
    assert latest_trading_session_date(at(16, 9, 29)) == datetime(2026, 12, 15).date()
    assert latest_trading_session_date(at(16, 9, 30)) == datetime(2026, 12, 16).date()


def test_cached_live_rows_change_order_and_never_call_the_network(client, monkeypatch):
    calls = []

    def boom(*_args, **_kwargs):
        calls.append("network")
        raise AssertionError("network call during /cards")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    monkeypatch.setattr("app.services.finnhub.FinnhubClient.get_quote", boom)
    monkeypatch.setattr("app.services.finnhub.FinnhubClient.get_company_news", boom)
    monkeypatch.setattr("app.services.finnhub.FinnhubClient.get_earnings_calendar", boom)

    _deactivate(GAMING | TRAVEL | MUSIC | AUTO)
    now = datetime.now(timezone.utc)
    quote = _session_quote(now)
    today = now.astimezone(NY).date()
    _add_company("AAAA", "Alpha", ["gaming"])
    _add_company(
        "ZZZN",
        "Older News",
        ["gaming"],
        latest_news_headline="Older real headline",
        latest_news_unix=(now - timedelta(hours=72)).timestamp(),
    )
    _add_company(
        "ZZZF",
        "Fresh News",
        ["gaming"],
        latest_news_headline="Fresh real headline",
        latest_news_unix=(now - timedelta(hours=1)).timestamp(),
    )
    _add_company("ZZZS", "Sentinel", ["gaming"], latest_news_headline=NO_RECENT_NEWS_SENTINEL)
    _add_company("ZZZM", "Message", ["gaming"], latest_news_headline=NO_RECENT_NEWS_MESSAGE)
    _add_company("ZZZE", "Earnings", ["gaming"])
    _add_company("STAL", "Stale Calendar", ["gaming"])
    from app.db import SessionLocal
    from app.models import EarningsCalendar

    session = SessionLocal()
    session.add(
        EarningsCalendar(
            ticker="ZZZE",
            report_date=(today + timedelta(days=3)).isoformat(),
            fetched_at=now.replace(tzinfo=None),
        )
    )
    session.add(
        EarningsCalendar(
            ticker="STAL",
            report_date=(today + timedelta(days=3)).isoformat(),
            fetched_at=(now - timedelta(days=3)).replace(tzinfo=None),
        )
    )
    session.commit()
    session.close()

    _add_company("DOWN", "Down", ["automobile"], current_price=10, price_change_percent=-3.0, latest_quote_at=quote)
    _add_company("UPUP", "Up", ["automobile"], current_price=10, price_change_percent=3.0, latest_quote_at=quote)
    _add_company("EDGE", "Edge", ["automobile"], current_price=10, price_change_percent=2.0, latest_quote_at=quote)
    _add_company("FLAT", "Flat", ["automobile"], current_price=10, price_change_percent=0.5, latest_quote_at=quote)
    _add_company("TINY", "Tiny", ["automobile"], current_price=10, price_change_percent=1.99, latest_quote_at=quote)
    _add_company(
        "OLDQ",
        "Old Quote",
        ["automobile"],
        current_price=10,
        price_change_percent=5.0,
        latest_quote_at=datetime(2020, 6, 3, 20, 0),
    )
    _add_company(
        "FUTR",
        "Future",
        ["automobile"],
        current_price=10,
        price_change_percent=9.0,
        latest_quote_at=(now + timedelta(minutes=10)).replace(tzinfo=None),
    )
    _add_company("NONE", "None", ["automobile"])

    gaming = _onboard(client, ["gaming"])
    auto = _onboard(client, ["automobile"])
    # Key unset: cached rows do not move the alphabetical order.
    assert _tickers(client, gaming) == ["AAAA", "STAL", "ZZZE", "ZZZF", "ZZZM", "ZZZN", "ZZZS"]
    assert _tickers(client, auto) == ["DOWN", "EDGE", "FLAT", "FUTR", "NONE", "OLDQ", "TINY", "UPUP"]

    monkeypatch.setenv("FINNHUB_API_KEY", "dummy-key")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "1")
    # Earnings +3, fresh news +2, older real news +1, sentinel / message / stale calendar 0.
    assert _tickers(client, gaming) == ["ZZZE", "ZZZF", "ZZZN", "AAAA", "STAL", "ZZZM", "ZZZS"]
    # +3% and -3% and exactly 2.0 tie. 1.99, a flat move, and an older session do not.
    # A future quote is not displayable, so it ties the empty card at 0.
    assert _tickers(client, auto) == ["DOWN", "EDGE", "UPUP", "FLAT", "OLDQ", "TINY", "FUTR", "NONE"]

    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "0")
    assert _tickers(client, auto) == ["DOWN", "EDGE", "FLAT", "FUTR", "NONE", "OLDQ", "TINY", "UPUP"]
    assert calls == []


# --- Diversity -------------------------------------------------------------------


def test_diversity_pass_keeps_at_most_two_gaming_cards_in_a_row(client):
    from app.services.ranking import apply_diversity

    sample = [
        {"ticker": "G1", "interest": "gaming"},
        {"ticker": "G2", "interest": "gaming"},
        {"ticker": "G3", "interest": "gaming"},
        {"ticker": "G4", "interest": "gaming"},
        {"ticker": "G5", "interest": "gaming"},
        {"ticker": "T1", "interest": "travel"},
    ]
    assert [card["ticker"] for card in apply_diversity(sample, {"gaming", "travel"})] == [
        "G1",
        "G2",
        "T1",
        "G3",
        "G4",
        "G5",
    ]
    assert apply_diversity(sample, {"gaming"}) == sample

    user_id = _onboard(client, ["gaming", "travel"])
    for ticker in ("NVDA", "RBLX", "MSFT"):
        assert client.post("/like", json={"user_id": user_id, "ticker": ticker}).status_code == 200
    cards = _cards(client, user_id)
    assert [card["ticker"] for card in cards] == [
        "AMD",
        "NTES",
        "ABNB",
        "SONY",
        "TTWO",
        "BKNG",
        "U",
        "DAL",
        "EXPE",
        "HLT",
        "LUV",
        "MAR",
        "UBER",
    ]
    assert cards == _cards(client, user_id)
    _assert_no_third_while_another_remains(cards)
    # The third slot is Travel only because diversity ran before limit.
    assert _tickers(client, user_id, limit=3) == ["AMD", "NTES", "ABNB"]


# --- sub_theme -------------------------------------------------------------------


def test_every_seed_company_has_its_locked_sub_theme(client):
    import json

    from app.db import SessionLocal
    from app.models import Company, CompanyInterest
    from app.seed.load_seed import SEED_PATH

    payload = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    file_themes = {row["ticker"]: row["sub_theme"] for row in payload["companies"]}
    assert {ticker: file_themes[ticker] for ticker in SUB_THEME} == SUB_THEME
    assert len(file_themes) == 80

    session = SessionLocal()
    companies = session.query(Company).all()
    by_ticker = {company.ticker: company for company in companies}
    assert set(SUB_THEME) <= set(by_ticker)
    assert len(by_ticker) == 80
    for ticker, theme in SUB_THEME.items():
        company = by_ticker[ticker]
        assert company.sub_theme == theme
        interests = [
            row.interest
            for row in session.query(CompanyInterest).filter(CompanyInterest.ticker == company.ticker).all()
        ]
        assert interests == [THEME_INTEREST[theme]]
    session.close()
    # The request above only touches the database. Startup already loaded the seed.
    assert client.get("/health").status_code == 200


def test_same_sub_theme_like_promotes_rivn_and_a_pass_demotes_bwa(client):
    user_id = _onboard(client, ["automobile"])
    assert _tickers(client, user_id) == ["APTV", "BWA", "F", "GM", "RACE", "RIVN", "TM", "TSLA"]
    assert client.post("/like", json={"user_id": user_id, "ticker": "TSLA"}).status_code == 200
    cards = _cards(client, user_id)
    assert [card["ticker"] for card in cards] == ["RIVN", "APTV", "BWA", "F", "GM", "RACE", "TM"]
    rivn = cards[0]
    assert rivn["because_liked"] == "Tesla"
    assert rivn["interest"] == "automobile"
    for ticker in ("F", "GM", "TM", "RACE", "APTV", "BWA"):
        card = next(item for item in cards if item["ticker"] == ticker)
        assert card["because_liked"] is None
    assert "TSLA" not in {card["ticker"] for card in cards}

    # A later like in the same sub_theme wins. An equal timestamp uses ticker A-Z.
    _add_company("ZEV", "Zev Motors", ["automobile"], sub_theme="auto_ev", short_name="Zev")
    from app.models import Like

    assert client.post("/like", json={"user_id": user_id, "ticker": "ZEV"}).status_code == 200
    _stamp(Like, user_id, "TSLA", datetime(2026, 1, 1))
    _stamp(Like, user_id, "ZEV", datetime(2026, 6, 1))
    assert next(card for card in _cards(client, user_id) if card["ticker"] == "RIVN")["because_liked"] == "Zev"
    _stamp(Like, user_id, "ZEV", datetime(2026, 1, 1))
    assert next(card for card in _cards(client, user_id) if card["ticker"] == "RIVN")["because_liked"] == "Tesla"

    _deactivate({"ZEV"})
    passed = _onboard(client, ["automobile"])
    assert client.post("/dislike", json={"user_id": passed, "ticker": "APTV"}).status_code == 200
    order = _tickers(client, passed)
    assert order == ["F", "GM", "RACE", "RIVN", "TM", "TSLA", "BWA"]
    assert order.index("BWA") == len(order) - 1


def test_blank_sub_theme_does_not_borrow_a_name_or_a_boost(client):
    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    rivn = session.get(Company, "RIVN")
    rivn.sub_theme = "   "
    session.commit()
    session.close()

    user_id = _onboard(client, ["automobile"])
    assert client.post("/like", json={"user_id": user_id, "ticker": "TSLA"}).status_code == 200
    cards = _cards(client, user_id)
    rivn_card = next(card for card in cards if card["ticker"] == "RIVN")
    assert rivn_card["because_liked"] is None
    assert [card["ticker"] for card in cards] == ["APTV", "BWA", "F", "GM", "RACE", "RIVN", "TM"]


def test_legacy_company_without_sub_theme_uses_the_e1_name_rules(client):
    _add_company("NOSUB", "No Theme Co", ["gaming", "music"])
    _add_company("LIKE", "Liked Co", ["gaming", "music"], short_name="Liked")
    _add_company("ONLY", "Only Gaming", ["gaming"])

    single = _onboard(client, ["gaming"])
    assert client.post("/like", json={"user_id": single, "ticker": "LIKE"}).status_code == 200
    cards = _cards(client, single)
    # The shown interest is not enough. The extra Music tag still is, for a fixture with no sub_theme.
    nosub = next(card for card in cards if card["ticker"] == "NOSUB")
    assert nosub["because_liked"] == "Liked"
    only = next(card for card in cards if card["ticker"] == "ONLY")
    assert only["because_liked"] is None
    # The extra tag does not change the score. Alphabetical order still holds among equal scores
    # once the same-sub_theme seed names are accounted for: NOSUB has no sub_theme boost.
    assert cards.index(nosub) > cards.index(next(card for card in cards if card["ticker"] == "AMD"))

    both = _onboard(client, ["gaming", "travel"])
    assert client.post("/like", json={"user_id": both, "ticker": "LIKE"}).status_code == 200
    shared = next(card for card in _cards(client, both) if card["ticker"] == "ONLY")
    assert shared["because_liked"] == "Liked"


def test_old_sqlite_file_gains_sub_theme_and_the_loader_fills_it(tmp_path, monkeypatch):
    db_file = tmp_path / "old.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        """
        CREATE TABLE companies (
            ticker VARCHAR(32) NOT NULL PRIMARY KEY,
            company_name VARCHAR(255) NOT NULL,
            short_name TEXT,
            short_description TEXT,
            current_price FLOAT,
            price_change_percent FLOAT,
            holder_count INTEGER,
            latest_news_headline TEXT,
            latest_news_summary TEXT,
            latest_news_date VARCHAR(32),
            latest_quote_at DATETIME,
            latest_news_source TEXT,
            latest_news_url TEXT,
            latest_news_id TEXT,
            latest_news_unix FLOAT,
            quarterly_summary TEXT,
            last_quarter_date VARCHAR(32),
            logo_url TEXT,
            status VARCHAR(16),
            data_updated_at DATETIME
        )
        """
    )
    conn.execute(
        "INSERT INTO companies (ticker, company_name, short_name, status, holder_count) "
        "VALUES ('NVDA', 'NVIDIA Corporation', 'NVIDIA', 'active', 7)"
    )
    conn.commit()
    conn.close()

    def columns():
        check = sqlite3.connect(db_file)
        try:
            return [row[1] for row in check.execute("PRAGMA table_info(companies)")]
        finally:
            check.close()

    assert "sub_theme" not in columns()
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + db_file.resolve().as_posix())
    monkeypatch.setenv("FINNHUB_API_KEY", "")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "0")

    from app.main import create_app

    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200
        from app.db import SessionLocal, init_db
        from app.models import Company
        from app.seed.load_seed import load_seed

        init_db()
        session = SessionLocal()
        nvda = session.get(Company, "NVDA")
        amd = session.get(Company, "AMD")
        assert nvda.holder_count == 7
        assert nvda.company_name == "NVIDIA Corporation"
        assert nvda.sub_theme == "gaming_chips"
        assert amd.sub_theme == "gaming_chips"
        assert session.query(Company).filter(Company.sub_theme.isnot(None)).count() == 80
        nvda.sub_theme = None
        session.commit()
        session.close()
        assert load_seed() == 80
        session = SessionLocal()
        assert session.get(Company, "NVDA").sub_theme == "gaming_chips"
        assert session.get(Company, "NVDA").holder_count == 7
        session.close()

    assert columns().count("sub_theme") == 1


# --- Locked scope ----------------------------------------------------------------


def test_cards_stay_inside_interests_and_the_response_shape(client, monkeypatch):
    calls = []

    def boom(*_args, **_kwargs):
        calls.append("network")
        raise AssertionError("network call during /cards")

    monkeypatch.setattr("urllib.request.urlopen", boom)

    user_id = _onboard(client, ["gaming"])
    other = _onboard(client, ["automobile"])
    assert client.post("/like", json={"user_id": user_id, "ticker": "NVDA"}).status_code == 200
    assert client.post("/dislike", json={"user_id": user_id, "ticker": "AMD"}).status_code == 200
    # Another user's like must not move this user's cold automobile deck.
    assert _tickers(client, other) == ["APTV", "BWA", "F", "GM", "RACE", "RIVN", "TM", "TSLA"]

    from app.db import SessionLocal
    from app.models import CompanyInterest

    session = SessionLocal()
    why = {(row.ticker, row.interest): row.why_line for row in session.query(CompanyInterest).all()}
    session.close()

    cards = _cards(client, user_id)
    tickers = {card["ticker"] for card in cards}
    assert tickers == GAMING - {"NVDA", "AMD"}
    assert tickers.isdisjoint(TRAVEL | MUSIC | AUTO)
    assert set(CardOut.model_fields) == CARD_KEYS
    for card in cards:
        assert set(card) == CARD_KEYS
        assert "sub_theme" not in card
        assert "rank_score" not in card
        assert card["interest"] == "gaming"
        assert card["why_line"] == why[(card["ticker"], "gaming")]
        assert card["why_line"].strip()
    assert calls == []


def test_diversity_helper_preserves_a_single_leftover_interest():
    from app.services.ranking import apply_diversity

    cards = [
        {"ticker": "T1", "interest": "travel"},
        {"ticker": "T2", "interest": "travel"},
        {"ticker": "T3", "interest": "travel"},
        {"ticker": "G1", "interest": "gaming"},
    ]
    assert [card["ticker"] for card in apply_diversity(cards, {"gaming", "travel"})] == [
        "T1",
        "T2",
        "G1",
        "T3",
    ]
