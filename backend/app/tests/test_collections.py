"""GET /collections reads the cache only. Prices and headlines here are fixtures."""

from __future__ import annotations

import inspect
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from app.errors import BAD_REQUEST, UNKNOWN_INTEREST, USER_NOT_FOUND
from app.interests import INTEREST_LABELS
from app.services.catalysts import SKEW
from app.services.news import NO_RECENT_NEWS_MESSAGE, NO_RECENT_NEWS_SENTINEL

NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 11, 13, 18, 30, tzinfo=NY)  # Friday 6:30 PM ET
ORDER = ("earnings_week", "moving", "in_news")
_MISSING = object()


def _ny(year, month, day, hour, minute=0, second=0) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=NY)


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(timezone.utc).replace(tzinfo=None)


def _onboard(client, interests):
    response = client.post("/onboarding", json={"interests": interests})
    assert response.status_code == 200, response.text
    return response.json()["user_id"]


def _edit(apply):
    from app.db import SessionLocal

    session = SessionLocal()
    try:
        apply(session)
        session.commit()
    finally:
        session.close()


def _company(session, ticker):
    from app.models import Company

    company = session.get(Company, ticker)
    assert company is not None
    return company


def _quote(session, ticker, when: datetime, price, pct):
    company = _company(session, ticker)
    company.current_price = price
    company.price_change_percent = pct
    company.latest_quote_at = _naive(when)


def _earnings(session, ticker, report_date, hour, fetched_at: datetime):
    from app.models import EarningsCalendar

    row = session.get(EarningsCalendar, ticker)
    if row is None:
        session.add(
            EarningsCalendar(
                ticker=ticker,
                report_date=report_date,
                hour=hour,
                fetched_at=_naive(fetched_at),
            )
        )
        return
    row.report_date = report_date
    row.hour = hour
    row.fetched_at = _naive(fetched_at)


def _news(session, ticker, when: datetime, headline, source=None, url=None):
    company = _company(session, ticker)
    company.latest_news_headline = headline
    company.latest_news_unix = when.astimezone(timezone.utc).timestamp()
    company.latest_news_source = source
    company.latest_news_url = url
    # A stored calendar day must not be what the collection prints.
    company.latest_news_date = "2026-01-15"


def _block_network(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("network call during GET /collections")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    monkeypatch.setattr("app.services.finnhub.FinnhubClient.get_quote", boom)
    monkeypatch.setattr("app.services.finnhub.FinnhubClient.get_company_news", boom)
    monkeypatch.setattr("app.services.finnhub.FinnhubClient.get_earnings_calendar", boom)
    monkeypatch.setattr("app.services.finnhub.FinnhubClient.get_profile", boom)
    monkeypatch.setattr("app.services.sec_filings.refresh_liked_8k_filings", boom)


def _arm(monkeypatch, moment=NOW, *, live=True):
    _block_network(monkeypatch)
    if live:
        monkeypatch.setattr("app.routers.collections.finnhub_mode_label", lambda: "on")
    if moment is not None:
        frozen = moment
        monkeypatch.setattr("app.services.collections.current_time", lambda: frozen)


def _get(client, user_id, interest=_MISSING):
    params = {"user_id": user_id}
    if interest is not _MISSING:
        params["interest"] = interest
    response = client.get("/collections", params=params)
    assert response.status_code == 200, response.text
    body = response.json()
    _assert_generated_copy(body)
    return body


def _section(body, interest):
    found = [section for section in body["sections"] if section["interest"] == interest]
    assert len(found) == 1
    return found[0]


def _collection(body, interest, collection_id):
    section = _section(body, interest)
    found = [item for item in section["collections"] if item["id"] == collection_id]
    assert len(found) == 1
    ids = [item["id"] for item in section["collections"]]
    assert ids == [name for name in ORDER if name in ids]
    return found[0]


def _tickers(collection):
    return [item["ticker"] for item in collection["items"]]


def _assert_api_error(response, status, code, detail):
    assert response.status_code == status
    assert response.json() == {"detail": detail, "code": code}


def _assert_generated_copy(body):
    from app.services.sec_text import _ADVICE

    extra = re.compile(r"\b(?:top|best|hot|winners|losers)\b", re.IGNORECASE)
    relative = re.compile(r"\b(?:today|tomorrow)\b", re.IGNORECASE)
    for section in body["sections"]:
        assert section["interest"] in set(INTEREST_LABELS)
        for collection in section["collections"]:
            chunks = [collection["name"], collection["subtitle"], collection["updated_label"]]
            if collection["helper"] is not None:
                chunks.append(collection["helper"])
            if collection["id"] != "in_news":
                chunks.extend(item["fact_line"] for item in collection["items"])
            for text in chunks:
                assert _ADVICE.search(text) is None, text
                assert extra.search(text) is None, text
                assert relative.search(text) is None, text
            assert "today" not in collection["updated_label"].lower()
            assert "tomorrow" not in collection["updated_label"].lower()


def test_latest_trading_session_rules():
    from app.services.collections import latest_trading_session_ny

    friday = _ny(2026, 11, 13, 12).date()
    monday = _ny(2026, 11, 16, 12).date()
    tuesday = _ny(2026, 11, 17, 12).date()
    assert latest_trading_session_ny(_ny(2026, 11, 14, 15, 0)) == friday
    assert latest_trading_session_ny(_ny(2026, 11, 15, 11, 0)) == friday
    assert latest_trading_session_ny(_ny(2026, 11, 16, 9, 29)) == friday
    assert latest_trading_session_ny(_ny(2026, 11, 16, 9, 30)) == monday
    assert latest_trading_session_ny(_ny(2026, 11, 17, 9, 29)) == monday
    assert latest_trading_session_ny(_ny(2026, 11, 17, 9, 30)) == tuesday
    assert latest_trading_session_ny(_ny(2026, 11, 13, 18, 30)) == friday


def test_advice_guard_rejects_listed_words():
    from app.services.collections import (
        EARNINGS_HELPER,
        EARNINGS_NAME,
        EARNINGS_SUBTITLE,
        MOVING_NAME,
        MOVING_SUBTITLE,
        NEWS_NAME,
        NEWS_SUBTITLE,
        _plain,
    )

    for text in (
        EARNINGS_NAME,
        EARNINGS_SUBTITLE,
        EARNINGS_HELPER,
        MOVING_NAME,
        MOVING_SUBTITLE,
        NEWS_NAME,
        NEWS_SUBTITLE,
        "Expected to share results on Thu, Nov 19, before the market opens.",
        "Expected to share results on Thu, Nov 19, after the market closes.",
        "Expected to share results on Thu, Nov 19.",
        "Up 2.0% on Fri, Nov 13.",
        "Down 2.0% on Fri, Nov 13.",
        "Updated Fri, Nov 13, 4:00 PM ET",
        "shareholders voted",
        "threshold",
    ):
        assert _plain(text), text
    for text in (
        "Please buy this",
        "a hold rating",
        "the best list",
        "hot stocks",
        "top picks",
        "winners",
        "losers",
        "results today",
        "out tomorrow",
        "big move",
        "time to look",
        "should you care",
        "don't miss this",
        "soared overnight",
        "crashed",
    ):
        assert not _plain(text), text


def test_collections_source_does_not_fetch(client):
    from app.routers import collections as router_mod
    from app.services import collections as service_mod

    router_source = inspect.getsource(router_mod)
    service_source = inspect.getsource(service_mod)
    for source in (router_source, service_source):
        assert "urlopen" not in source
        assert "finnhub.io" not in source
        assert "sec.gov" not in source
        assert "API_KEY" not in source
    assert "FinnhubClient" not in router_source
    assert "get_quote" not in router_source
    assert "get_earnings_calendar" not in router_source
    assert "finnhub" not in service_source.lower()


def test_openapi_documents_collection_errors(client):
    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/collections"]["get"]
    assert operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"] == (
        "#/components/schemas/CollectionsOut"
    )
    for status in ("400", "404", "405", "422", "500"):
        body = operation["responses"][status]["content"]["application/json"]["schema"]
        assert body["$ref"] == "#/components/schemas/ApiErrorOut"
        assert "HTTPValidationError" not in str(operation["responses"][status])
    params = {item["name"]: item for item in operation["parameters"]}
    assert params["user_id"]["required"] is True
    assert params["interest"].get("required", False) is False
    item = schema["components"]["schemas"]["CollectionItemOut"]["properties"]
    assert set(item) == {
        "ticker",
        "name",
        "fact_line",
        "headline",
        "news_source",
        "news_date_label",
        "news_url",
    }
    assert schema["components"]["schemas"]["CollectionOut"]["properties"]["id"]["enum"] == [
        "earnings_week",
        "moving",
        "in_news",
    ]


def test_validation_errors_even_when_live_data_is_off(client, monkeypatch):
    from app.services.live import finnhub_mode_label

    _block_network(monkeypatch)
    assert finnhub_mode_label() == "off"

    missing_user = client.get("/collections")
    _assert_api_error(missing_user, 422, "bad_request", BAD_REQUEST)
    assert "loc" not in missing_user.text
    assert "user_id" not in missing_user.text

    unknown = client.get("/collections", params={"user_id": "nobody", "interest": "nope"})
    _assert_api_error(unknown, 404, "not_found", USER_NOT_FOUND)

    user_id = _onboard(client, ["gaming"])
    for bad in ("sports", "nope", "", "   ", "games"):
        response = client.get("/collections", params={"user_id": user_id, "interest": bad})
        _assert_api_error(response, 400, "bad_request", UNKNOWN_INTEREST)
        assert bad.strip() not in response.text or bad.strip() == ""

    posted = client.post("/collections", params={"user_id": user_id})
    _assert_api_error(posted, 405, "bad_request", BAD_REQUEST)
    allow = {part.strip() for part in posted.headers["allow"].split(",")}
    assert "GET" in allow


def test_live_data_off_returns_empty_sections(client, monkeypatch):
    from app.services.live import finnhub_mode_label

    _block_network(monkeypatch)
    assert finnhub_mode_label() == "off"
    user_id = _onboard(client, ["gaming"])

    def setup(session):
        _quote(session, "NVDA", _ny(2026, 11, 13, 16, 0), 10, 4)
        _quote(session, "AMD", _ny(2026, 11, 13, 16, 0), 10, 3)

    _edit(setup)
    assert _get(client, user_id) == {"sections": []}

    _arm(monkeypatch, NOW, live=True)
    body = _get(client, user_id)
    assert _tickers(_collection(body, "Gaming", "moving")) == ["NVDA", "AMD"]


def test_no_network_calls(client, monkeypatch):
    _arm(monkeypatch, NOW)
    user_id = _onboard(client, ["gaming"])

    def setup(session):
        _quote(session, "NVDA", _ny(2026, 11, 13, 16, 0), 10, 3)
        _quote(session, "AMD", _ny(2026, 11, 13, 16, 0), 10, 3)
        _earnings(session, "NVDA", "2026-11-19", "bmo", NOW)
        _earnings(session, "AMD", "2026-11-18", "amc", NOW)
        _news(session, "NVDA", NOW - timedelta(hours=1), "NVIDIA ships a chip", "Example Wire", "https://example.com/nvda")
        _news(session, "AMD", NOW - timedelta(hours=2), "AMD ships a board", None, None)

    _edit(setup)
    body = _get(client, user_id)
    assert [item["id"] for item in _section(body, "Gaming")["collections"]] == list(ORDER)
    unknown = client.get("/collections", params={"user_id": "nobody"})
    _assert_api_error(unknown, 404, "not_found", USER_NOT_FOUND)


def test_price_threshold_signs_rounding_and_names(client, monkeypatch):
    _arm(monkeypatch, NOW)
    user_id = _onboard(client, ["gaming"])
    quoted = _ny(2026, 11, 13, 16, 0)
    # 1.96 rounds to 2.0 for display and must still fail the raw 2.0 gate.
    assert f"{abs(Decimal(str(1.96)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)):.1f}" == "2.0"
    assert abs(1.96) < 2.0

    def setup(session):
        _quote(session, "RBLX", quoted, 10, -2.06)
        _quote(session, "MSFT", quoted, 10, 2.05)
        _quote(session, "U", quoted, 10, 2.04)
        _quote(session, "AMD", quoted, 10, 2.0)
        _quote(session, "NVDA", quoted, 10, -2.0)
        _quote(session, "SONY", quoted, 10, 1.99)
        _quote(session, "TTWO", quoted, 10, -1.99)
        _quote(session, "NTES", quoted, 10, 1.96)
        _company(session, "U").short_name = "   "
        _company(session, "AMD").short_name = "Best"
        _company(session, "NVDA").short_name = "  NVIDIA  "

    _edit(setup)
    body = _get(client, user_id)
    collection = _collection(body, "Gaming", "moving")
    assert collection["name"] == "Price moves"
    assert collection["subtitle"] == "Moved 2% or more, largest move first."
    assert collection["helper"] is None
    assert collection["updated_label"] == "Updated Fri, Nov 13, 4:00 PM ET"
    assert collection["updated_at"] == "2026-11-13T21:00:00+00:00"
    assert collection["items"] == [
        _item("RBLX", "Roblox", "Down 2.1% on Fri, Nov 13."),
        _item("MSFT", "Microsoft", "Up 2.1% on Fri, Nov 13."),
        _item("U", "Unity Software Inc.", "Up 2.0% on Fri, Nov 13."),
        _item("AMD", "Best", "Up 2.0% on Fri, Nov 13."),
        _item("NVDA", "NVIDIA", "Down 2.0% on Fri, Nov 13."),
    ]
    assert "today" not in str(collection).lower()
    assert "tomorrow" not in str(collection).lower()


def test_stale_and_unusable_quotes_are_excluded(client, monkeypatch):
    _arm(monkeypatch, NOW)
    user_id = _onboard(client, ["gaming"])

    def setup(session):
        _quote(session, "NVDA", _ny(2026, 11, 13, 17, 0), 10, 4)
        _quote(session, "AMD", _ny(2026, 11, 13, 16, 0), 10, 3)
        _quote(session, "MSFT", _ny(2026, 11, 12, 16, 0), 10, 9)
        _quote(session, "RBLX", _ny(2026, 11, 13, 16, 0), 0, 5)
        _quote(session, "SONY", _ny(2026, 11, 13, 16, 0), -1, 5)
        _quote(session, "TTWO", _ny(2026, 11, 13, 16, 0), 10, float("nan"))
        company = _company(session, "NTES")
        company.current_price = 10
        company.price_change_percent = None
        company.latest_quote_at = None
        _quote(session, "U", NOW + timedelta(minutes=10), 10, 8)

    _edit(setup)
    body = _get(client, user_id)
    assert _tickers(_collection(body, "Gaming", "moving")) == ["NVDA", "AMD"]

    def within_skew(session):
        _quote(session, "U", NOW + SKEW, 10, 8)

    _edit(within_skew)
    included = _get(client, user_id)
    assert _tickers(_collection(included, "Gaming", "moving")) == ["U", "NVDA", "AMD"]

    def beyond_skew(session):
        _quote(session, "U", NOW + SKEW + timedelta(seconds=1), 10, 8)

    _edit(beyond_skew)
    excluded = _get(client, user_id)
    assert _tickers(_collection(excluded, "Gaming", "moving")) == ["NVDA", "AMD"]

    def not_a_number(session):
        _quote(session, "RBLX", _ny(2026, 11, 13, 16, 0), float("inf"), 5)
        _quote(session, "SONY", _ny(2026, 11, 13, 16, 0), 10, float("-inf"))

    _edit(not_a_number)
    still = _get(client, user_id)
    assert "RBLX" not in _tickers(_collection(still, "Gaming", "moving"))
    assert "SONY" not in _tickers(_collection(still, "Gaming", "moving"))


def test_weekend_and_premarket_use_the_latest_session(client, monkeypatch):
    _arm(monkeypatch, NOW)
    user_id = _onboard(client, ["gaming"])

    def setup(session):
        _quote(session, "NVDA", _ny(2026, 11, 13, 17, 0), 10, 4)
        _quote(session, "AMD", _ny(2026, 11, 13, 16, 0), 10, 3)
        _quote(session, "MSFT", _ny(2026, 11, 16, 9, 30), 10, 3)
        _quote(session, "RBLX", _ny(2026, 11, 16, 9, 31), 10, 4)
        _quote(session, "SONY", _ny(2026, 11, 17, 9, 30), 10, 3)
        _quote(session, "TTWO", _ny(2026, 11, 17, 9, 31), 10, 4)

    _edit(setup)

    def expect(moment, tickers, fact_bit, label, updated_at):
        _arm(monkeypatch, moment)
        collection = _collection(_get(client, user_id), "Gaming", "moving")
        assert _tickers(collection) == tickers
        for item in collection["items"]:
            assert fact_bit in item["fact_line"]
            assert "today" not in item["fact_line"].lower()
            assert "tomorrow" not in item["fact_line"].lower()
        assert collection["updated_label"] == label
        assert collection["updated_at"] == updated_at

    friday = (["NVDA", "AMD"], "on Fri, Nov 13.", "Updated Fri, Nov 13, 4:00 PM ET", "2026-11-13T21:00:00+00:00")
    monday = (["RBLX", "MSFT"], "on Mon, Nov 16.", "Updated Mon, Nov 16, 9:30 AM ET", "2026-11-16T14:30:00+00:00")
    tuesday = (["TTWO", "SONY"], "on Tue, Nov 17.", "Updated Tue, Nov 17, 9:30 AM ET", "2026-11-17T14:30:00+00:00")
    expect(_ny(2026, 11, 14, 15, 0), *friday)
    expect(_ny(2026, 11, 15, 11, 0), *friday)
    expect(_ny(2026, 11, 16, 9, 0), *friday)
    expect(_ny(2026, 11, 16, 9, 29), *friday)
    expect(_ny(2026, 11, 16, 9, 30), *monday)
    expect(_ny(2026, 11, 16, 15, 0), *monday)
    expect(_ny(2026, 11, 17, 9, 29), *monday)
    expect(_ny(2026, 11, 17, 9, 30), *tuesday)
    expect(NOW, *friday)


def test_updated_label_clock(client, monkeypatch):
    _arm(monkeypatch, NOW)
    user_id = _onboard(client, ["gaming"])

    def expect(older, label, updated_at):
        def setup(session):
            _quote(session, "AMD", older, 10, 3)
            _quote(session, "NVDA", older + timedelta(minutes=5), 10, 4)

        _edit(setup)
        collection = _collection(_get(client, user_id), "Gaming", "moving")
        assert collection["updated_label"] == label
        assert collection["updated_at"] == updated_at
        assert "today" not in collection["updated_label"].lower()

    expect(_ny(2026, 11, 13, 0, 0), "Updated Fri, Nov 13, 12:00 AM ET", "2026-11-13T05:00:00+00:00")
    expect(_ny(2026, 11, 13, 12, 0), "Updated Fri, Nov 13, 12:00 PM ET", "2026-11-13T17:00:00+00:00")
    expect(_ny(2026, 11, 13, 1, 5), "Updated Fri, Nov 13, 1:05 AM ET", "2026-11-13T06:05:00+00:00")


def test_earnings_window_hour_and_freshness(client, monkeypatch):
    _arm(monkeypatch, NOW)
    user_id = _onboard(client, ["gaming"])

    def setup(session):
        _earnings(session, "TTWO", "2026-11-13", "dmh", NOW)
        _earnings(session, "AMD", "2026-11-19", " BMO ", NOW - timedelta(days=2))
        _earnings(session, "NTES", "2026-11-19T05:00:00", "", NOW)
        _earnings(session, "NVDA", "2026-11-20", "AMC", NOW)
        _earnings(session, "MSFT", "2026-11-19", "bmo", NOW - timedelta(days=2) - timedelta(seconds=1))
        _earnings(session, "RBLX", "2026-11-12", "bmo", NOW)
        _earnings(session, "SONY", "2026-11-21", "amc", NOW)
        _earnings(session, "U", "11/19/2026", "bmo", NOW)

    _edit(setup)
    collection = _collection(_get(client, user_id), "Gaming", "earnings_week")
    assert collection["name"] == "Upcoming results"
    assert collection["subtitle"] == "Expected to share quarterly results in the next 7 days, soonest first."
    assert collection["helper"] == "Companies share their results every three months."
    assert collection["updated_label"] == "Updated Wed, Nov 11, 6:30 PM ET"
    assert collection["updated_at"] == "2026-11-11T23:30:00+00:00"
    assert [(item["ticker"], item["fact_line"]) for item in collection["items"]] == [
        ("TTWO", "Expected to share results on Fri, Nov 13."),
        ("AMD", "Expected to share results on Thu, Nov 19, before the market opens."),
        ("NTES", "Expected to share results on Thu, Nov 19."),
        ("NVDA", "Expected to share results on Fri, Nov 20, after the market closes."),
    ]
    for item in collection["items"]:
        assert item["headline"] is None
        assert item["news_source"] is None
        assert item["news_date_label"] is None
        assert item["news_url"] is None
        assert "today" not in item["fact_line"].lower()
        assert "tomorrow" not in item["fact_line"].lower()


def test_earnings_cap_keeps_five_in_sort_order(client, monkeypatch):
    _arm(monkeypatch, NOW)
    user_id = _onboard(client, ["gaming"])

    def setup(session):
        _earnings(session, "AMD", "2026-11-13", None, _ny(2026, 11, 13, 17, 0))
        _earnings(session, "MSFT", "2026-11-14", None, _ny(2026, 11, 13, 16, 30))
        _earnings(session, "NVDA", "2026-11-15", None, _ny(2026, 11, 13, 16, 0))
        _earnings(session, "RBLX", "2026-11-16", None, _ny(2026, 11, 13, 18, 0))
        _earnings(session, "SONY", "2026-11-17", None, _ny(2026, 11, 13, 17, 30))
        _earnings(session, "TTWO", "2026-11-17", None, _ny(2026, 11, 13, 15, 0))
        _earnings(session, "NTES", "2026-11-12", None, NOW)
        _earnings(session, "U", "2026-11-21", None, NOW)

    _edit(setup)
    collection = _collection(_get(client, user_id), "Gaming", "earnings_week")
    assert _tickers(collection) == ["AMD", "MSFT", "NVDA", "RBLX", "SONY"]
    assert collection["items"][0]["fact_line"] == "Expected to share results on Fri, Nov 13."
    assert collection["items"][4]["fact_line"] == "Expected to share results on Tue, Nov 17."
    assert collection["updated_label"] == "Updated Fri, Nov 13, 4:00 PM ET"
    assert collection["updated_at"] == "2026-11-13T21:00:00+00:00"
    assert "TTWO" not in _tickers(collection)


def test_moving_cap_keeps_five_in_sort_order(client, monkeypatch):
    _arm(monkeypatch, NOW)
    user_id = _onboard(client, ["gaming"])

    def setup(session):
        _quote(session, "TTWO", _ny(2026, 11, 13, 17, 0), 10, 10)
        _quote(session, "SONY", _ny(2026, 11, 13, 16, 30), 10, -9)
        _quote(session, "RBLX", _ny(2026, 11, 13, 16, 0), 10, 8)
        _quote(session, "NVDA", _ny(2026, 11, 13, 15, 0), 10, 7)
        _quote(session, "AMD", _ny(2026, 11, 13, 14, 0), 10, 5)
        _quote(session, "MSFT", _ny(2026, 11, 13, 13, 0), 10, 5)

    _edit(setup)
    collection = _collection(_get(client, user_id), "Gaming", "moving")
    assert [(item["ticker"], item["fact_line"]) for item in collection["items"]] == [
        ("TTWO", "Up 10.0% on Fri, Nov 13."),
        ("SONY", "Down 9.0% on Fri, Nov 13."),
        ("RBLX", "Up 8.0% on Fri, Nov 13."),
        ("NVDA", "Up 7.0% on Fri, Nov 13."),
        ("AMD", "Up 5.0% on Fri, Nov 13."),
    ]
    assert collection["updated_label"] == "Updated Fri, Nov 13, 2:00 PM ET"
    assert collection["updated_at"] == "2026-11-13T19:00:00+00:00"


def test_news_window_source_url_and_sentinels(client, monkeypatch):
    _arm(monkeypatch, NOW)
    user_id = _onboard(client, ["gaming"])
    tied = NOW - timedelta(minutes=10)

    def setup(session):
        _news(
            session,
            "RBLX",
            tied,
            "Analysts say buy the dip",
            "Brief",
            "http://example.com/rblx",
        )
        _news(
            session,
            "MSFT",
            NOW - timedelta(minutes=30),
            'Say "hello"  now',
            "Desk",
            "  https://example.com/msft  ",
        )
        _news(session, "AMD", _ny(2026, 11, 12, 22, 0), "AMD ships a board", "  ", "ftp://files.example/a")
        _news(
            session,
            "NVDA",
            NOW - timedelta(hours=48),
            "NVIDIA ships a chip",
            "Example Wire",
            "https://example.com/nvda",
        )
        _news(session, "SONY", NOW - timedelta(hours=48) - timedelta(seconds=1), "Sony posts a story", "Wire", "https://example.com/sony")
        _news(session, "TTWO", NOW - timedelta(hours=1), NO_RECENT_NEWS_SENTINEL, "Wire", "https://example.com/ttwo")
        _news(session, "NTES", NOW - timedelta(hours=1), NO_RECENT_NEWS_MESSAGE, "Wire", "https://example.com/ntes")
        _news(session, "U", NOW - timedelta(hours=1), "   ", "Wire", "https://example.com/u")

    _edit(setup)
    collection = _collection(_get(client, user_id), "Gaming", "in_news")
    assert collection["name"] == "In the news"
    assert collection["subtitle"] == "A headline from the last 48 hours, newest first."
    assert collection["helper"] is None
    assert collection["updated_label"] == "Updated Wed, Nov 11, 6:30 PM ET"
    assert collection["updated_at"] == "2026-11-11T23:30:00+00:00"
    assert collection["items"] == [
        _news_item(
            "RBLX",
            "Roblox",
            '"Analysts say buy the dip" (Brief, Nov 13).',
            "Analysts say buy the dip",
            "Brief",
            "Nov 13",
            "http://example.com/rblx",
        ),
        _news_item(
            "MSFT",
            "Microsoft",
            '"Say "hello"  now" (Desk, Nov 13).',
            'Say "hello"  now',
            "Desk",
            "Nov 13",
            "https://example.com/msft",
        ),
        _news_item(
            "AMD",
            "AMD",
            '"AMD ships a board" (Nov 12).',
            "AMD ships a board",
            None,
            "Nov 12",
            None,
        ),
        _news_item(
            "NVDA",
            "NVIDIA",
            '"NVIDIA ships a chip" (Example Wire, Nov 11).',
            "NVIDIA ships a chip",
            "Example Wire",
            "Nov 11",
            "https://example.com/nvda",
        ),
    ]
    rendered = str(collection)
    assert "Jan 15" not in rendered
    assert NO_RECENT_NEWS_SENTINEL not in rendered
    assert NO_RECENT_NEWS_MESSAGE not in rendered

    def still_out(session):
        _news(session, "U", tied, "Unity posts an update", None, "http://example.com/unity")
        company = _company(session, "U")
        company.latest_news_unix = 0
        _news(session, "SONY", NOW + SKEW + timedelta(seconds=1), "Sony posts a story", "Wire", "https://example.com/sony")

    _edit(still_out)
    unchanged = _collection(_get(client, user_id), "Gaming", "in_news")
    assert _tickers(unchanged) == ["RBLX", "MSFT", "AMD", "NVDA"]

    def tie_and_skew(session):
        _news(session, "U", tied, "Unity posts an update", None, "http://example.com/unity")
        _news(session, "SONY", NOW + timedelta(minutes=4), "Sony posts a story", "Wire", "https://example.com/sony")

    _edit(tie_and_skew)
    expanded = _collection(_get(client, user_id), "Gaming", "in_news")
    assert _tickers(expanded) == ["SONY", "RBLX", "U", "MSFT", "AMD"]
    assert expanded["items"][2]["fact_line"] == '"Unity posts an update" (Nov 13).'
    assert expanded["items"][2]["news_url"] == "http://example.com/unity"
    assert expanded["updated_label"] == "Updated Thu, Nov 12, 10:00 PM ET"
    assert expanded["updated_at"] == "2026-11-13T03:00:00+00:00"
    assert "NVDA" not in _tickers(expanded)


def test_dislikes_likes_and_interest_isolation(client, monkeypatch):
    _arm(monkeypatch, NOW)
    user_id = _onboard(client, ["travel", "gaming"])
    quoted = _ny(2026, 11, 13, 16, 0)

    def setup(session):
        _quote(session, "NVDA", quoted, 10, 4)
        _quote(session, "RBLX", quoted, 10, 3)
        _quote(session, "AMD", quoted, 10, 8)
        _quote(session, "MSFT", quoted, 10, 9)
        _quote(session, "BKNG", quoted, 20, 5)
        _quote(session, "ABNB", quoted, 20, 4)
        _quote(session, "SPOT", quoted, 15, 6)
        _quote(session, "LYV", quoted, 15, 5)
        _quote(session, "TSLA", quoted, 30, 7)
        _quote(session, "F", quoted, 12, 3)
        _company(session, "RBLX").short_name = "   "
        _company(session, "MSFT").status = "delisted"

    _edit(setup)
    assert client.post("/like", json={"user_id": user_id, "ticker": "NVDA"}).status_code == 200
    assert client.post("/dislike", json={"user_id": user_id, "ticker": "AMD"}).status_code == 200

    body = _get(client, user_id)
    assert [section["interest"] for section in body["sections"]] == ["Gaming", "Travel"]
    gaming = _collection(body, "Gaming", "moving")
    assert [(item["ticker"], item["name"]) for item in gaming["items"]] == [
        ("NVDA", "NVIDIA"),
        ("RBLX", "Roblox Corporation"),
    ]
    assert _tickers(_collection(body, "Travel", "moving")) == ["BKNG", "ABNB"]
    shown = {
        item["ticker"]
        for section in body["sections"]
        for collection in section["collections"]
        for item in collection["items"]
    }
    assert shown.isdisjoint({"AMD", "MSFT", "SPOT", "LYV", "TSLA", "F"})

    music = _get(client, user_id, interest="Music")
    assert [section["interest"] for section in music["sections"]] == ["Music"]
    assert _tickers(_collection(music, "Music", "moving")) == ["SPOT", "LYV"]

    lowered = _get(client, user_id, interest=" gaming ")
    assert [section["interest"] for section in lowered["sections"]] == ["Gaming"]
    upper = _get(client, user_id, interest="AUTOMOBILE")
    assert _tickers(_collection(upper, "Automobile", "moving")) == ["TSLA", "F"]


def test_collection_order_and_section_omission(client, monkeypatch):
    _arm(monkeypatch, NOW)
    user_id = _onboard(client, ["music", "gaming"])

    def setup(session):
        _quote(session, "NVDA", _ny(2026, 11, 13, 17, 0), 10, 4)
        _quote(session, "AMD", _ny(2026, 11, 13, 16, 0), 10, 3)
        _earnings(session, "NVDA", "2026-11-19", "bmo", NOW)
        _earnings(session, "AMD", "2026-11-18", "amc", NOW)
        _news(session, "NVDA", NOW - timedelta(hours=1), "NVIDIA ships a chip", "Example Wire", "https://example.com/nvda")
        _news(session, "AMD", NOW - timedelta(hours=2), "AMD ships a board", None, None)

    _edit(setup)
    body = _get(client, user_id)
    assert [section["interest"] for section in body["sections"]] == ["Gaming"]
    assert [item["id"] for item in _section(body, "Gaming")["collections"]] == list(ORDER)
    assert _collection(body, "Gaming", "earnings_week")["items"][0]["fact_line"] == (
        "Expected to share results on Wed, Nov 18, after the market closes."
    )

    def drop_earnings(session):
        _earnings(session, "AMD", "2026-11-18", "amc", NOW - timedelta(days=3))

    _edit(drop_earnings)
    hidden_earnings = _get(client, user_id)
    assert [item["id"] for item in _section(hidden_earnings, "Gaming")["collections"]] == [
        "moving",
        "in_news",
    ]

    def drop_moving(session):
        _quote(session, "AMD", _ny(2026, 11, 13, 16, 0), 10, 0.5)

    _edit(drop_moving)
    only_news = _get(client, user_id)
    assert [item["id"] for item in _section(only_news, "Gaming")["collections"]] == ["in_news"]

    def drop_news(session):
        _news(session, "AMD", NOW - timedelta(hours=2), NO_RECENT_NEWS_SENTINEL, None, None)

    _edit(drop_news)
    assert _get(client, user_id) == {"sections": []}


def _item(ticker, name, fact_line):
    return {
        "ticker": ticker,
        "name": name,
        "fact_line": fact_line,
        "headline": None,
        "news_source": None,
        "news_date_label": None,
        "news_url": None,
    }


def _news_item(ticker, name, fact_line, headline, source, date_label, url):
    return {
        "ticker": ticker,
        "name": name,
        "fact_line": fact_line,
        "headline": headline,
        "news_source": source,
        "news_date_label": date_label,
        "news_url": url,
    }
