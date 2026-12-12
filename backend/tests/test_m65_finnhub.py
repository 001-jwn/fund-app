"""Milestone 6.5 discover logos, cached Finnhub fallback, and quote hydration.

Live Finnhub is never called. Tests replace finnhub_get_json or read a
SQLite cache row. No API key is required for the injected path.
"""

from __future__ import annotations

import urllib.error
from datetime import datetime, timedelta
from io import BytesIO

import pytest

from app.services.discover import (
    FINNHUB_MISS_TTL_SECONDS,
    FINNHUB_PROFILE_TTL_SECONDS,
    FINNHUB_QUOTE_TTL_SECONDS,
    FINNHUB_TIMEOUT_SECONDS,
    TIMEOUT_SECONDS,
    pick_us_equity,
)


def _search(client, query, **params):
    return client.get("/discover/search", params={"q": query, **params})


def _copy():
    import json
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "app" / "seed" / "discovery_copy.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _install_finnhub(monkeypatch, handler):
    calls = []

    def fake(url, timeout=FINNHUB_TIMEOUT_SECONDS):
        calls.append((url, timeout))
        outcome = handler(url)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr("app.services.discover.finnhub_get_json", fake)
    return calls


def _install_product(monkeypatch, handler):
    calls = []

    def fake(url, timeout=TIMEOUT_SECONDS):
        calls.append(url)
        outcome = handler(url)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr("app.services.discover.http_get_json", fake)
    return calls


def _kinds(calls):
    kinds = []
    for url, timeout in calls:
        assert timeout == FINNHUB_TIMEOUT_SECONDS
        assert "token=" not in url.lower()
        if "/search?" in url:
            assert "exchange=US" in url
            kinds.append("search")
        elif "/stock/profile2" in url:
            kinds.append("profile")
        elif "/quote?" in url:
            kinds.append("quote")
        else:
            kinds.append(url)
    return kinds


def _product(name, brands, owner):
    return {
        "status": 1,
        "product": {"product_name": name, "brands": brands, "brand_owner": owner},
    }


def _set_company(ticker, **fields):
    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    company = session.get(Company, ticker)
    assert company is not None
    for name, value in fields.items():
        setattr(company, name, value)
    session.commit()
    session.close()


def _cache_rows():
    from app.db import SessionLocal
    from app.models import DiscoverFinnhubCache

    session = SessionLocal()
    try:
        return session.query(DiscoverFinnhubCache).all()
    finally:
        session.close()


def _age(key, **fields):
    from app.db import SessionLocal
    from app.models import DiscoverFinnhubCache

    session = SessionLocal()
    row = session.get(DiscoverFinnhubCache, key)
    assert row is not None
    for name, value in fields.items():
        setattr(row, name, value)
    session.commit()
    session.close()


def _zedu_handler(symbol="ZEDU", description="Zedunko Holdings Inc.", name="Zedunko Holdings Inc.", logo="https://example.com/zedu.png", quote=(35.405, 1.6509)):
    def handler(url):
        if "/search?" in url:
            return 200, {
                "count": 4,
                "result": [
                    {
                        "description": "Zedunko Holdings PLC",
                        "symbol": "ZEDU.L",
                        "type": "Common Stock",
                    },
                    {"description": "Zedunko ETF", "symbol": "ZETF", "type": "ETP"},
                    {"description": "Unrelated Holdings", "symbol": "AAAA", "type": "Common Stock"},
                    {
                        "description": description,
                        "symbol": symbol,
                        "type": "Common Stock",
                    },
                ],
            }
        if "/stock/profile2" in url:
            assert f"symbol={symbol}" in url
            assert "ZEDU.L" not in url
            return 200, {
                "name": name,
                "ticker": symbol,
                "exchange": "NASDAQ NMS - GLOBAL MARKET",
                "finnhubIndustry": "Beverages",
                "logo": logo,
            }
        if "/quote?" in url:
            assert f"symbol={symbol}" in url
            if isinstance(quote, Exception):
                raise quote
            if quote is None:
                return 429, None
            price, pct = quote
            return 200, {"c": price, "dp": pct}
        raise AssertionError(url)

    return handler


def test_pick_us_equity_keeps_one_clean_us_match():
    assert pick_us_equity(
        "Zedunko",
        [
            {"symbol": "ZEDU.L", "description": "Zedunko Holdings PLC", "type": "Common Stock"},
            {"symbol": "ZETF", "description": "Zedunko ETF", "type": "ETP"},
            {"symbol": "ZEDUP", "description": "Zedunko Preferred", "type": "Preferred Stock"},
            {"symbol": "AAAA", "description": "Unrelated", "type": "Common Stock"},
            {"symbol": "ZEDU", "description": "Zedunko Holdings, Inc.", "type": "Common Stock"},
        ],
    )["symbol"] == "ZEDU"
    exact = pick_us_equity(
        "ZEDU",
        [
            {"symbol": "AAAA", "description": "Zedunko Holdings", "type": "Common Stock"},
            {"symbol": "ZEDU", "description": "Other", "type": "ETP"},
        ],
    )
    assert exact["symbol"] == "ZEDU"
    assert pick_us_equity(
        "BRK.F",
        [{"symbol": "BRK.F", "description": "Berkshire", "type": "Common Stock"}],
    ) is None
    assert pick_us_equity(
        "brk.b",
        [{"symbol": "BRK.B", "description": "Berkshire", "type": "Common Stock"}],
    )["symbol"] == "BRK.B"
    assert pick_us_equity(
        "RACE.MI",
        [{"symbol": "RACE.MI", "description": "Ferrari", "type": "Common Stock"}],
    ) is None
    assert pick_us_equity(
        "ZE",
        [{"symbol": "ZEDU", "description": "ZE Holdings", "type": "Common Stock"}],
    ) is None
    assert pick_us_equity(
        "ZE",
        [{"symbol": "ZE", "description": "Nope", "type": "Unit"}],
    )["symbol"] == "ZE"
    assert pick_us_equity(
        "Zedunko Labs",
        [{"symbol": "ZEDU", "description": "Zedunko Holdings", "type": "Common Stock"}],
    ) is None
    assert pick_us_equity(
        "Realty",
        [{"symbol": "O", "description": "Realty Income", "type": "REIT"}],
    )["symbol"] == "O"
    assert pick_us_equity(
        "Depositary",
        [{"symbol": "BABA", "description": "Depositary shares", "type": "ADR"}],
    )["symbol"] == "BABA"


def test_directory_examples_logos_and_catalog_mirror(client, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("directory hits must not call the network")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    copy = _copy()
    neutrogena = _search(client, "Neutrogena")
    assert neutrogena.status_code == 200, neutrogena.text
    body = neutrogena.json()["results"][0]
    assert body["state"] == "other_public"
    assert body["brand_name"] == "Neutrogena"
    assert body["ticker"] == "KVUE"
    assert body["parent_name"] == "Kenvue Inc."
    assert body["logo_url"].startswith("https://www.google.com/s2/favicons?domain=kenvue.com")
    assert body["current_price"] is None
    assert body["price_change_percent"] is None
    assert body["card"] is None

    burman = _search(client, "Burman's").json()["results"][0]
    assert burman["state"] == "private"
    assert burman["brand_name"] == "Burman's"
    assert burman["parent_name"] == "ALDI Group"
    assert burman["ticker"] is None
    assert burman["logo_url"].startswith("https://www.google.com/s2/favicons?domain=aldi.us")
    assert burman["current_price"] is None
    assert burman["price_change_percent"] is None
    assert burman["note"] == copy["private_company_blurbs"]["entries"]["Burman's"]
    alias = _search(client, "Burmans").json()["results"][0]
    assert alias["brand_name"] == "Burman's"
    assert alias["parent_name"] == "ALDI Group"

    _set_company(
        "PEP",
        logo_url="https://example.com/pep.png",
        current_price=42.0,
        price_change_percent=1.0,
        latest_quote_at=datetime(2026, 12, 11, 15, 0, 0),
    )
    gatorade = _search(client, "Gatorade").json()["results"][0]
    assert gatorade["state"] == "catalog_public"
    assert gatorade["logo_url"] == "https://example.com/pep.png"
    assert gatorade["card"]["logo_url"] == "https://example.com/pep.png"
    assert gatorade["current_price"] is None
    assert gatorade["price_change_percent"] is None
    assert gatorade["card"]["current_price"] == 42.0


def test_pytest_blocks_live_finnhub_without_an_injected_helper(client, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("pytest must not call Finnhub")

    monkeypatch.setenv("FINNHUB_API_KEY", "dummy")
    monkeypatch.delenv("FUND_OFFLINE", raising=False)
    monkeypatch.setattr("urllib.request.urlopen", boom)
    missing = _search(client, "zznotabrand")
    assert missing.status_code == 200, missing.text
    assert missing.json()["results"] == []
    assert _cache_rows() == []


def test_short_query_does_not_call_finnhub(client, monkeypatch):
    calls = _install_finnhub(monkeypatch, lambda url: (_ for _ in ()).throw(AssertionError(url)))
    response = _search(client, "z")
    assert response.status_code == 200, response.text
    assert calls == []


def test_finnhub_request_uses_shared_pace_header_and_four_second_timeout(monkeypatch, tmp_path):
    from app.services import finnhub as finnhub_mod
    from app.services.discover import finnhub_get_json

    seen = {"pace": []}

    def spy(interval=None):
        seen["pace"].append(interval)

    def fake_open(request, timeout=0):
        seen["timeout"] = timeout
        seen["header"] = request.get_header("X-finnhub-token")
        seen["url"] = request.full_url
        raise urllib.error.HTTPError(
            request.full_url,
            429,
            "slow",
            hdrs=None,
            fp=BytesIO(b""),
        )

    monkeypatch.setenv("FINNHUB_API_KEY", "dummy")
    monkeypatch.setattr(finnhub_mod, "pace_finnhub", spy)
    monkeypatch.setattr("urllib.request.urlopen", fake_open)
    status, body = finnhub_get_json(
        "https://finnhub.io/api/v1/quote?symbol=AAPL",
        FINNHUB_TIMEOUT_SECONDS,
    )
    assert status == 429
    assert body is None
    assert seen["timeout"] == 4.0
    assert seen["header"] == "dummy"
    assert "dummy" not in seen["url"]
    assert "token=" not in seen["url"].lower()

    client = finnhub_mod.FinnhubClient(
        api_key="dummy",
        allow_live=True,
        cache_dir=tmp_path,
        min_interval_sec=1.1,
    )
    client._throttle()
    assert seen["pace"] == [None, 1.1]


def test_fallback_hit_is_cached_and_quote_refreshes_after_ten_minutes(client, monkeypatch):
    calls = _install_finnhub(monkeypatch, _zedu_handler())
    first = _search(client, "Zedunko")
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["empty_message"] is None
    result = body["results"][0]
    assert result["state"] == "other_public"
    assert result["ticker"] == "ZEDU"
    assert result["brand_name"] == "Zedunko Holdings Inc."
    assert result["parent_name"] == "Zedunko Holdings Inc."
    assert result["logo_url"] == "https://example.com/zedu.png"
    assert result["current_price"] == pytest.approx(35.405)
    assert result["price_change_percent"] == pytest.approx(1.6509)
    assert result["card"] is None
    assert result["note"] == (
        "Public company traded on NASDAQ NMS - GLOBAL MARKET (Beverages)."
    )
    assert result["ownership_line"] == "Zedunko Holdings Inc. (ZEDU) is a public company."
    assert _kinds(calls) == ["search", "profile", "quote"]

    second = _search(client, "Zedunko")
    assert second.json()["results"][0]["current_price"] == pytest.approx(35.405)
    assert _kinds(calls) == ["search", "profile", "quote"]

    from app.db import utcnow

    _age(
        "zedunko",
        quote_fetched_at=utcnow() - timedelta(seconds=FINNHUB_QUOTE_TTL_SECONDS + 5),
    )
    third = _search(client, "zedunko")
    assert third.json()["results"][0]["ticker"] == "ZEDU"
    assert _kinds(calls) == ["search", "profile", "quote", "quote"]

    _age(
        "zedunko",
        fetched_at=utcnow() - timedelta(seconds=FINNHUB_PROFILE_TTL_SECONDS + 5),
    )
    fourth = _search(client, "Zedunko")
    assert fourth.json()["results"][0]["logo_url"] == "https://example.com/zedu.png"
    assert _kinds(calls) == ["search", "profile", "quote", "quote", "search", "profile", "quote"]


def test_catalog_ticker_from_finnhub_upgrades_to_a_card(client, monkeypatch):
    _set_company(
        "NVDA",
        logo_url="https://example.com/nvda.png",
        current_price=10.0,
        price_change_percent=1.25,
        latest_quote_at=datetime(2026, 12, 11, 15, 0, 0),
    )
    calls = _install_finnhub(
        monkeypatch,
        _zedu_handler(
            symbol="NVDA",
            description="zzwidgetfoundry Holdings",
            name="NVIDIA Corporation",
            logo="https://example.com/from-finnhub.png",
        ),
    )
    response = _search(client, "zzwidgetfoundry")
    assert response.status_code == 200, response.text
    result = response.json()["results"][0]
    assert result["state"] == "catalog_public"
    assert result["ticker"] == "NVDA"
    assert result["brand_name"] == "NVIDIA"
    assert result["card"]["ticker"] == "NVDA"
    assert result["card"]["current_price"] == 10.0
    assert result["logo_url"] == "https://example.com/nvda.png"
    assert result["card"]["logo_url"] == "https://example.com/nvda.png"
    assert result["current_price"] is None
    assert result["note"] is None
    assert _kinds(calls) == ["search", "profile", "quote"]


def test_confirmed_miss_is_cached_for_a_day(client, monkeypatch):
    calls = _install_finnhub(
        monkeypatch,
        lambda url: (200, {"count": 0, "result": []}) if "/search?" in url else (_ for _ in ()).throw(AssertionError(url)),
    )
    first = _search(client, "zznotabrand")
    assert first.status_code == 200
    assert first.json()["results"] == []
    assert first.json()["empty_message"]
    assert _kinds(calls) == ["search"]
    second = _search(client, "zznotabrand")
    assert second.json()["results"] == []
    assert _kinds(calls) == ["search"]
    rows = _cache_rows()
    assert len(rows) == 1
    assert rows[0].query_key == "zznotabrand"
    assert rows[0].found is False

    from app.db import utcnow

    _age(
        "zznotabrand",
        fetched_at=utcnow() - timedelta(seconds=FINNHUB_MISS_TTL_SECONDS + 5),
    )
    third = _search(client, "zznotabrand")
    assert third.status_code == 200
    assert _kinds(calls) == ["search", "search"]


def test_filtered_symbols_and_empty_profiles_are_cached_misses(client, monkeypatch):
    def handler(url):
        if "/search?" in url and "q=zedunko" in url.lower():
            return 200, {
                "count": 2,
                "result": [
                    {"symbol": "ZEDU.L", "description": "Zedunko Holdings", "type": "Common Stock"},
                    {"symbol": "ZEDUP", "description": "Zedunko", "type": "Preferred Stock"},
                ],
            }
        if "/search?" in url:
            return 200, {
                "count": 1,
                "result": [
                    {
                        "symbol": "EMTY",
                        "description": "zzemptyprofile Holdings",
                        "type": "Common Stock",
                    },
                ],
            }
        if "/stock/profile2" in url:
            assert "symbol=EMTY" in url
            return 200, {}
        raise AssertionError(url)

    calls = _install_finnhub(monkeypatch, handler)
    foreign = _search(client, "Zedunko")
    assert foreign.json()["results"] == []
    assert _kinds(calls) == ["search"]
    again = _search(client, "Zedunko")
    assert again.json()["results"] == []
    assert _kinds(calls) == ["search"]

    empty = _search(client, "zzemptyprofile")
    assert empty.json()["results"] == []
    assert _kinds(calls) == ["search", "search", "profile"]
    assert _search(client, "zzemptyprofile").json()["results"] == []
    assert _kinds(calls) == ["search", "search", "profile"]
    rows = {row.query_key: row.found for row in _cache_rows()}
    assert rows["zedunko"] is False
    assert rows["zzemptyprofile"] is False


def test_upstream_errors_are_not_cached_and_stay_http_200(client, monkeypatch):
    mode = {"kind": "429"}

    def handler(url):
        if mode["kind"] == "429":
            return 429, None
        if mode["kind"] == "500":
            return 500, None
        raise TimeoutError("timed out")

    calls = _install_finnhub(monkeypatch, handler)
    for kind, query in (("429", "zzrateybrand"), ("500", "zzserverbrand"), ("timeout", "zztimeoutbrand")):
        mode["kind"] = kind
        before = len(calls)
        response = _search(client, query)
        assert response.status_code == 200, response.text
        assert response.json()["results"] == []
        assert len(calls) == before + 1
        assert _cache_rows() == []
        again = _search(client, query)
        assert again.status_code == 200
        assert len(calls) == before + 2
        assert _cache_rows() == []


def test_quote_error_does_not_cache_a_price_and_retries(client, monkeypatch):
    quotes = {"n": 0}

    def handler(url):
        if "/search?" in url or "/stock/profile2" in url:
            return _zedu_handler()(url)
        quotes["n"] += 1
        if quotes["n"] == 1:
            return 429, None
        return 200, {"c": 12.5, "dp": -0.5}

    calls = _install_finnhub(monkeypatch, handler)
    first = _search(client, "Zedunko").json()["results"][0]
    assert first["state"] == "other_public"
    assert first["logo_url"] == "https://example.com/zedu.png"
    assert first["current_price"] is None
    assert first["price_change_percent"] is None
    assert _kinds(calls) == ["search", "profile", "quote"]
    row = next(row for row in _cache_rows() if row.query_key == "zedunko")
    assert row.found is True
    assert row.quote_fetched_at is None

    second = _search(client, "Zedunko").json()["results"][0]
    assert second["current_price"] == pytest.approx(12.5)
    assert second["price_change_percent"] == pytest.approx(-0.5)
    assert _kinds(calls) == ["search", "profile", "quote", "quote"]


def test_zero_price_is_not_invented(client, monkeypatch):
    calls = _install_finnhub(monkeypatch, _zedu_handler(quote=(0, 1.5)))
    result = _search(client, "Zedunko").json()["results"][0]
    assert result["current_price"] is None
    assert result["price_change_percent"] is None
    assert result["logo_url"] == "https://example.com/zedu.png"
    _search(client, "Zedunko")
    assert _kinds(calls) == ["search", "profile", "quote"]


def test_unsafe_logo_is_dropped(client, monkeypatch):
    calls = _install_finnhub(
        monkeypatch,
        _zedu_handler(logo="javascript:alert(1)"),
    )
    result = _search(client, "Zedunko").json()["results"][0]
    assert result["logo_url"] is None
    assert result["ticker"] == "ZEDU"
    assert _kinds(calls) == ["search", "profile", "quote"]


def test_directory_other_public_hydrates_a_cached_or_live_quote(client, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("a cached quote must not call the network")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    from app.db import SessionLocal, utcnow
    from app.models import DiscoverFinnhubCache

    session = SessionLocal()
    now = utcnow()
    session.add(
        DiscoverFinnhubCache(
            query_key="ticker:KVUE",
            found=True,
            ticker="KVUE",
            current_price=35.405,
            price_change_percent=1.6509,
            quote_fetched_at=now,
            fetched_at=now,
        )
    )
    session.commit()
    session.close()
    cached = _search(client, "Neutrogena").json()["results"][0]
    assert cached["logo_url"].startswith("https://www.google.com/s2/favicons?domain=kenvue.com")
    assert cached["current_price"] == pytest.approx(35.405)
    assert cached["price_change_percent"] == pytest.approx(1.6509)
    assert "Public company traded on" not in (cached["note"] or "")

    _age(
        "ticker:KVUE",
        quote_fetched_at=utcnow() - timedelta(seconds=FINNHUB_QUOTE_TTL_SECONDS + 5),
    )
    stale = _search(client, "Neutrogena").json()["results"][0]
    assert stale["current_price"] is None
    assert stale["logo_url"].startswith("https://")

    calls = _install_finnhub(
        monkeypatch,
        lambda url: (200, {"c": 40.0, "dp": 2.0}) if "/quote?" in url and "symbol=KVUE" in url else (_ for _ in ()).throw(AssertionError(url)),
    )
    live = _search(client, "Neutrogena").json()["results"][0]
    assert live["current_price"] == pytest.approx(40.0)
    assert live["price_change_percent"] == pytest.approx(2.0)
    assert live["logo_url"].startswith("https://www.google.com/s2/favicons?domain=kenvue.com")
    assert _kinds(calls) == ["quote"]
    again = _search(client, "Neutrogena")
    assert again.json()["results"][0]["current_price"] == pytest.approx(40.0)
    assert _kinds(calls) == ["quote"]


def test_directory_quote_error_is_not_cached(client, monkeypatch):
    calls = _install_finnhub(monkeypatch, lambda url: (429, None))
    body = _search(client, "Neutrogena").json()["results"][0]
    assert body["ticker"] == "KVUE"
    assert body["logo_url"].startswith("https://")
    assert body["current_price"] is None
    assert body["price_change_percent"] is None
    assert _cache_rows() == []
    _search(client, "Neutrogena")
    assert len(calls) == 2


def test_barcode_falls_through_to_finnhub_after_a_directory_miss(client, monkeypatch):
    products = _install_product(
        monkeypatch,
        lambda url: (200, _product("Zedunko soda", "Zedunko", "Otherco"))
        if "999000111222" in url and "openfoodfacts" in url
        else (404, None),
    )
    calls = _install_finnhub(monkeypatch, _zedu_handler())
    first = client.get("/discover/barcode/999000111222")
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["state"] == "other_public"
    assert body["lookup_available"] is True
    assert body["scanned_brand"] == "Zedunko"
    assert body["result"]["ticker"] == "ZEDU"
    assert body["result"]["logo_url"] == "https://example.com/zedu.png"
    assert body["result"]["current_price"] == pytest.approx(35.405)
    assert body["message"] is None
    assert _kinds(calls) == ["search", "profile", "quote"]
    assert "q=Zedunko" in calls[0][0]
    assert "Otherco" not in calls[0][0]
    product_calls = len(products)
    second = client.get("/discover/barcode/999000111222")
    assert second.json()["result"]["ticker"] == "ZEDU"
    assert len(products) == product_calls
    assert _kinds(calls) == ["search", "profile", "quote"]


def test_barcode_owner_is_used_when_the_brand_misses(client, monkeypatch):
    _install_product(
        monkeypatch,
        lambda url: (200, _product("Mystery can", "Nopezzz", "Zedunko"))
        if "888000111222" in url and "openfoodfacts" in url
        else (404, None),
    )

    def handler(url):
        if "/search?" in url and "q=Nopezzz" in url:
            return 200, {"count": 0, "result": []}
        return _zedu_handler()(url)

    calls = _install_finnhub(monkeypatch, handler)
    body = client.get("/discover/barcode/888000111222").json()
    assert body["scanned_brand"] == "Nopezzz"
    assert body["state"] == "other_public"
    assert body["result"]["ticker"] == "ZEDU"
    assert _kinds(calls) == ["search", "search", "profile", "quote"]


def test_barcode_finnhub_error_stays_not_found_and_is_not_cached(client, monkeypatch):
    _install_product(
        monkeypatch,
        lambda url: (200, _product("Rate limited soda", "zzrateybrand", None))
        if "777000111222" in url
        else (404, None),
    )
    calls = _install_finnhub(monkeypatch, lambda url: (429, None))
    first = client.get("/discover/barcode/777000111222")
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["state"] == "not_found"
    assert body["lookup_available"] is True
    assert body["scanned_brand"] == "zzrateybrand"
    assert body["result"] is None
    assert "zzrateybrand" in body["message"]
    assert _cache_rows() == []
    second = client.get("/discover/barcode/777000111222")
    assert second.status_code == 200
    assert second.json()["state"] == "not_found"
    assert len(calls) == 2


def test_barcode_can_upgrade_a_catalog_ticker(client, monkeypatch):
    _set_company(
        "NVDA",
        logo_url="https://example.com/nvda.png",
        current_price=11.0,
        price_change_percent=1.25,
        latest_quote_at=datetime(2026, 12, 11, 15, 0, 0),
    )
    _install_product(
        monkeypatch,
        lambda url: (200, _product("Widgetco chip", "Widgetco", None))
        if "666000111222" in url and "openfoodfacts" in url
        else (404, None),
    )
    _install_finnhub(
        monkeypatch,
        _zedu_handler(symbol="NVDA", description="Widgetco Holdings", name="NVIDIA Corporation"),
    )
    body = client.get("/discover/barcode/666000111222").json()
    assert body["state"] == "catalog_public"
    assert body["result"]["ticker"] == "NVDA"
    assert body["result"]["card"]["ticker"] == "NVDA"
    assert body["result"]["card"]["current_price"] == 11.0
    assert body["result"]["logo_url"] == "https://example.com/nvda.png"
    assert body["result"]["current_price"] is None


def test_known_barcode_does_not_call_finnhub_search(client, monkeypatch):
    _install_product(
        monkeypatch,
        lambda url: (200, _product("THIRST QUENCHER", "Gatorade", None))
        if "openfoodfacts" in url
        else (404, None),
    )
    calls = _install_finnhub(monkeypatch, lambda url: (_ for _ in ()).throw(AssertionError(url)))
    body = client.get("/discover/barcode/052000328660").json()
    assert body["state"] == "catalog_public"
    assert body["result"]["ticker"] == "PEP"
    assert calls == []
