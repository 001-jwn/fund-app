"""Milestone 6 discovery: brand search, cached barcodes, and discover likes."""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from pathlib import Path

import pytest

from app.services.discover import (
    FOUND_TTL_SECONDS,
    MISS_TTL_SECONDS,
    TIMEOUT_SECONDS,
    USER_AGENT,
    load_directory,
    normalize_name,
    strip_suffixes,
)

SEED_DIR = Path(__file__).resolve().parents[1] / "app" / "seed"
DIRECTORY_PATH = SEED_DIR / "brand_directory.json"
COPY_PATH = SEED_DIR / "discovery_copy.json"

OUTSIDE_INTERESTS = "That company doesn't match the interests you picked."


def _directory():
    return json.loads(DIRECTORY_PATH.read_text(encoding="utf-8"))


def _copy():
    return json.loads(COPY_PATH.read_text(encoding="utf-8"))


def _onboard(client, interests):
    response = client.post("/onboarding", json={"interests": interests})
    assert response.status_code == 200, response.text
    return response.json()["user_id"]


def _search(client, query, **params):
    response = client.get("/discover/search", params={"q": query, **params})
    return response


def _product(name, brands, owner):
    return {
        "status": 1,
        "product": {
            "product_name": name,
            "brands": brands,
            "brand_owner": owner,
        },
    }


def _install_fetcher(monkeypatch, handler):
    calls = []

    def fake(url, timeout=TIMEOUT_SECONDS):
        calls.append(url)
        outcome = handler(url)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr("app.services.discover.http_get_json", fake)
    return calls


def test_directory_and_copy_integrity(client):
    directory = _directory()
    copy = _copy()
    entries = directory["entries"]
    counts = {}
    for entry in entries:
        counts[entry["ownership"]] = counts.get(entry["ownership"], 0) + 1
    catalog = [entry for entry in entries if entry["ownership"] == "catalog_public"]
    catalog_tickers = {entry["ticker"] for entry in catalog}

    assert directory["version"] == "2.1"
    assert len(entries) == 1583
    assert counts == {"catalog_public": 772, "other_public": 665, "private": 146}
    assert len(catalog_tickers) == 160
    assert directory["stats"]["total_entries"] == 1583
    assert directory["stats"]["catalog_public_entries"] == 772
    assert directory["stats"]["catalog_public_unique_tickers"] == 160
    assert directory["stats"]["other_public_entries"] == 665
    assert directory["stats"]["private_entries"] == 146
    assert directory["stats"]["total_searchable_terms"] == sum(
        1 + len(entry["aliases"]) for entry in entries
    )
    assert all(entry["ticker"] for entry in catalog)
    assert all(entry["ticker"] for entry in entries if entry["ownership"] == "other_public")
    assert all(entry["ticker"] is None for entry in entries if entry["ownership"] == "private")
    assert all(
        isinstance(entry.get("logo_url"), str) and entry["logo_url"].startswith("https://")
        for entry in entries
        if entry["ownership"] in {"private", "other_public"}
    )
    assert all(
        isinstance(entry["logo_url"], str) and entry["logo_url"].startswith("https://")
        for entry in catalog
        if "logo_url" in entry
    )
    loaded = load_directory()
    assert len(loaded) == 1583
    assert sum(1 for entry in loaded if entry.state != "catalog_public" and entry.logo_url) == 811
    assert all(
        entry.logo_url is None or entry.logo_url.startswith("https://")
        for entry in loaded
        if entry.state == "catalog_public"
    )

    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    try:
        active = {
            row.ticker
            for row in session.query(Company.ticker).filter(Company.status == "active").all()
        }
    finally:
        session.close()
    assert active == catalog_tickers
    assert len(active) == 160

    private_brands = [entry["brand"] for entry in entries if entry["ownership"] == "private"]
    blurbs = copy["private_company_blurbs"]["entries"]
    assert copy["meta"]["task_id"] == "CW6.5-1"
    assert copy["meta"]["version"] == "2.0"
    assert copy["private_company_blurbs"]["count"] == 146
    assert len(private_brands) == 146
    assert len(blurbs) == 146
    assert set(blurbs) == set(private_brands)
    assert all(isinstance(text, str) and text.strip() for text in blurbs.values())

    owners: dict[str, set[tuple]] = {}
    for entry in load_directory():
        if entry.ticker:
            owner = ("ticker", entry.ticker)
        else:
            owner = ("private", entry.parent_name)
        keys = set()
        for name in (entry.brand, *entry.aliases):
            base = normalize_name(name)
            if not base:
                continue
            keys.add(base)
            stripped = strip_suffixes(base)
            if stripped:
                keys.add(stripped)
        for key in keys:
            owners.setdefault(key, set()).add(owner)
    collisions = {key: value for key, value in owners.items() if len(value) > 1}
    assert collisions == {}

    directory_bytes = DIRECTORY_PATH.read_bytes()
    copy_bytes = COPY_PATH.read_bytes()
    assert (
        hashlib.sha256(directory_bytes).hexdigest()
        == "fcc68803e5b22ba0f0e1d3b96baefb708bc70b1fff83ebbb7c9c7f13c75db2bf"
    )
    assert (
        hashlib.sha256(copy_bytes).hexdigest()
        == "42ae49e41b310336a4619880dd5e57c83602915ea6bb2cf9b035176c93fe3e54"
    )
    raw = (directory_bytes + copy_bytes).decode("utf-8").lower()
    assert "api_key" not in raw
    assert "bearer " not in raw
    assert "secret_key" not in raw
    assert "client_secret" not in raw
    assert "password" not in raw


def test_search_covers_all_four_states_and_normalizes_punctuation(client):
    copy = _copy()
    gatorade = _search(client, "  Gatorade  ")
    assert gatorade.status_code == 200, gatorade.text
    body = gatorade.json()
    assert body["query"] == "Gatorade"
    assert body["empty_message"] is None
    assert len(body["results"]) == 1
    pep = body["results"][0]
    assert pep["state"] == "catalog_public"
    assert pep["brand_name"] == "Gatorade"
    assert pep["ticker"] == "PEP"
    assert pep["parent_name"] == "PepsiCo, Inc."
    assert pep["ownership_line"] == "Gatorade is owned by PepsiCo, Inc. (PEP)."
    assert pep["note"] is None
    assert pep["already_liked"] is False
    assert pep["card"]["ticker"] == "PEP"
    assert "holder_count" not in pep["card"]

    neutrogena = _search(client, "Neutrogena").json()["results"]
    assert len(neutrogena) == 1
    kenvue = neutrogena[0]
    assert kenvue["state"] == "other_public"
    assert kenvue["ticker"] == "KVUE"
    assert kenvue["brand_name"] == "Neutrogena"
    assert kenvue["ownership_line"] == "Neutrogena is owned by Kenvue Inc. (KVUE)."
    assert kenvue["note"] == "Consumer health company spun off from Johnson & Johnson in 2023."
    assert kenvue["card"] is None
    assert kenvue["already_liked"] is False

    trader = _search(client, "trader joes").json()["results"]
    assert len(trader) == 1
    private = trader[0]
    assert private["state"] == "private"
    assert private["brand_name"] == "Trader Joe's"
    assert private["matched_alias"] is None
    assert private["ticker"] is None
    assert private["parent_name"] == "Trader Joe's (Aldi Nord)"
    assert (
        private["ownership_line"]
        == "Trader Joe's is owned by Trader Joe's (Aldi Nord), a private company."
    )
    assert private["note"] == copy["private_company_blurbs"]["entries"]["Trader Joe's"]
    assert private["card"] is None

    dew = _search(client, "mtn dew").json()["results"][0]
    assert dew["brand_name"] == "Mountain Dew"
    assert dew["matched_alias"] == "Mtn Dew"
    assert dew["ticker"] == "PEP"

    missing = _search(client, "zzzznotabrand")
    assert missing.status_code == 200
    payload = missing.json()
    assert payload["results"] == []
    title = copy["states"]["not_found"]["search_title_template"].format(query="zzzznotabrand")
    assert payload["empty_message"] == title + " " + copy["states"]["not_found"]["search_body"]


def test_search_dedupes_parents_and_finds_tickers_and_company_names(client):
    pepsi = _search(client, "Pepsi").json()["results"]
    assert len(pepsi) == 1
    assert pepsi[0]["brand_name"] == "Pepsi"
    assert pepsi[0]["ticker"] == "PEP"
    assert pepsi[0]["state"] == "catalog_public"

    coke = _search(client, "Coca-Cola").json()["results"]
    assert len(coke) == 1
    assert coke[0]["brand_name"] == "Coca-Cola"
    assert coke[0]["ticker"] == "KO"

    ticker = _search(client, "PEP").json()["results"]
    assert len(ticker) == 1
    assert ticker[0]["ticker"] == "PEP"
    assert ticker[0]["brand_name"] == "PepsiCo"
    assert ticker[0]["state"] == "catalog_public"
    assert ticker[0]["card"]["company_name"] == "PepsiCo, Inc."

    nvidia = _search(client, "Nvidia").json()["results"]
    assert len(nvidia) == 1
    assert nvidia[0]["ticker"] == "NVDA"
    assert nvidia[0]["brand_name"] == "NVIDIA"
    assert nvidia[0]["state"] == "catalog_public"
    assert nvidia[0]["card"]["company_name"] == "NVIDIA Corporation"

    mars = _search(client, "Mars").json()["results"]
    assert "Mars" in {row["brand_name"] for row in mars}
    assert all(row["state"] == "private" for row in mars)
    assert all(row["ticker"] != "TJX" for row in mars)


def test_every_active_ticker_and_company_name_is_searchable(client):
    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    try:
        companies = session.query(Company).filter(Company.status == "active").all()
        pairs = [(company.ticker, company.company_name, company.short_name) for company in companies]
    finally:
        session.close()
    assert len(pairs) == 160
    for ticker, company_name, short_name in pairs:
        for query in (ticker, company_name, short_name):
            if not query:
                continue
            results = _search(client, query, limit=5).json()["results"]
            assert ticker in {row["ticker"] for row in results}, query


def test_search_user_likes_validation_and_no_network(client, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("search must not call the network")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    user_id = _onboard(client, ["food_drink"])
    before = _search(client, "Gatorade", user_id=user_id).json()["results"][0]
    assert before["already_liked"] is False
    assert before["card"]["interest"] == "food_drink"
    assert before["card"]["why_line"].startswith("You picked Food & Drink")

    _set_price("PEP", 42.0)
    liked = client.post("/like", json={"user_id": user_id, "ticker": "PEP", "source": "discover"})
    assert liked.status_code == 200, liked.text
    after = _search(client, "Gatorade", user_id=user_id).json()["results"][0]
    assert after["already_liked"] is True
    assert after["card"]["ticker"] == "PEP"

    gaming = _onboard(client, ["gaming"])
    outside = _search(client, "Gatorade", user_id=gaming).json()["results"][0]
    assert outside["already_liked"] is False
    assert outside["card"]["ticker"] == "PEP"

    blank = _search(client, "   ")
    assert blank.status_code == 400
    assert blank.json()["code"] == "bad_request"

    missing_user = _search(client, "Pepsi", user_id="missing-user")
    assert missing_user.status_code == 404
    assert missing_user.json()["code"] == "not_found"

    assert _search(client, "Pepsi", limit=0).status_code == 422
    assert _search(client, "Pepsi", limit=21).status_code == 422
    assert _search(client, "Pepsi", limit="nope").status_code == 422
    one = _search(client, "Mars", limit=1)
    assert one.status_code == 200
    assert len(one.json()["results"]) == 1


def test_barcode_resolves_catalog_other_and_private_without_network(client, monkeypatch):
    calls = _install_fetcher(
        monkeypatch,
        lambda url: _route_barcode(url),
    )

    gatorade = client.get("/discover/barcode/052000-328660")
    assert gatorade.status_code == 200, gatorade.text
    body = gatorade.json()
    assert body["barcode"] == "052000328660"
    assert body["state"] == "catalog_public"
    assert body["source"] == "openfoodfacts"
    assert body["lookup_available"] is True
    assert body["product_name"] == "THIRST QUENCHER"
    assert body["scanned_brand"] == "Gatorade"
    assert body["message"] is None
    assert body["result"]["ticker"] == "PEP"
    assert body["result"]["brand_name"] == "Gatorade"
    assert body["result"]["card"]["ticker"] == "PEP"
    assert calls[0].startswith(
        "https://world.openfoodfacts.org/api/v2/product/052000328660.json"
        "?fields=code,product_name,brands,brand_owner"
    )
    assert len(calls) == 1

    calls.clear()
    neutrogena = client.get("/discover/barcode/070501051054").json()
    assert neutrogena["state"] == "other_public"
    assert neutrogena["source"] == "openbeautyfacts"
    assert neutrogena["scanned_brand"] == "Neutrogena"
    assert neutrogena["result"]["ticker"] == "KVUE"
    assert neutrogena["result"]["card"] is None
    assert neutrogena["message"] is None
    assert "openfoodfacts.org" in calls[0]
    assert "openbeautyfacts.org" in calls[1]
    assert len(calls) == 2

    redbull = client.get("/discover/barcode/611269991000").json()
    assert redbull["state"] == "private"
    assert redbull["source"] == "openfoodfacts"
    assert redbull["result"]["brand_name"] == "Red Bull"
    assert redbull["result"]["ticker"] is None
    assert redbull["result"]["parent_name"] == "Red Bull GmbH"
    assert "Mateschitz" in redbull["result"]["note"]

    snickers = client.get("/discover/barcode/040000424314").json()
    assert snickers["state"] == "private"
    assert snickers["result"]["brand_name"] == "Snickers"
    assert snickers["result"]["parent_name"] == "Mars, Incorporated"
    assert snickers["scanned_brand"] == "Snickers"


def _route_barcode(url):
    if "052000328660" in url and "openfoodfacts" in url:
        return 200, _product("THIRST QUENCHER", "Gatorade", None)
    if "070501051054" in url and "openfoodfacts" in url:
        return 404, None
    if "070501051054" in url and "openbeautyfacts" in url:
        return 200, _product("Makeup Remover Cleansing Towelettes", "Neutrogena", None)
    if "611269991000" in url and "openfoodfacts" in url:
        return 200, _product("Energy Drink", "Red Bull", None)
    if "040000424314" in url and "openfoodfacts" in url:
        return 200, _product("Snickers", "Snickers", "Mars Chocolate North America LLC")
    if "openfoodfacts" in url or "openbeautyfacts" in url or "openproductsfacts" in url:
        return 404, None
    raise AssertionError(url)


def test_barcode_brand_priority_owner_fallback_and_gs1_ids(client, monkeypatch):
    def handler(url):
        if "012000001802" in url:
            return 200, _product(
                "Starbucks frappuccino chilled coffee drink",
                "Starbucks",
                "PepsiCo",
            )
        if "085239011898" in url:
            return 200, _product("Cheesecake sampler", None, "Target Stores")
        if "044000032029" in url:
            return 200, _product(
                "oreo cookies shelf",
                "Nabisco, Oreo",
                "Mondelez Int. US (0074819091009)",
            )
        if "0074819091009" in url:
            return 200, _product("Oreo", "Mondelez Int. US (0074819091009)", None)
        return 404, None

    _install_fetcher(monkeypatch, handler)

    starbucks = client.get("/discover/barcode/012000001802").json()
    assert starbucks["state"] == "catalog_public"
    assert starbucks["result"]["ticker"] == "SBUX"
    assert starbucks["result"]["brand_name"] == "Starbucks"
    assert starbucks["scanned_brand"] == "Starbucks"

    target = client.get("/discover/barcode/085239011898").json()
    assert target["state"] == "catalog_public"
    assert target["result"]["ticker"] == "TGT"
    assert target["result"]["brand_name"] == "Target"
    assert target["scanned_brand"] == "Target Stores"

    nabisco = client.get("/discover/barcode/044000032029").json()
    assert nabisco["result"]["ticker"] == "MDLZ"
    assert nabisco["scanned_brand"] == "Nabisco"
    assert nabisco["state"] == "catalog_public"

    mondelez = client.get("/discover/barcode/0074819091009").json()
    assert mondelez["state"] == "catalog_public"
    assert mondelez["result"]["ticker"] == "MDLZ"
    assert mondelez["scanned_brand"] == "Mondelez Int. US (0074819091009)"


def test_barcode_cache_ttl_and_upstream_errors_are_not_cached(client, monkeypatch):
    calls = {"n": 0}

    def handler(url):
        calls["n"] += 1
        if "052000328660" in url and "openfoodfacts" in url:
            return 200, _product("THIRST QUENCHER", "Gatorade", None)
        if "000000000000" in url:
            if "openfoodfacts" in url:
                return 200, {"status": 0}
            return 404, None
        if "111111111111" in url:
            raise TimeoutError("timed out")
        if "222222222222" in url:
            return 429, None
        return 404, None

    _install_fetcher(monkeypatch, handler)

    first = client.get("/discover/barcode/052000328660")
    assert first.status_code == 200
    assert first.json()["result"]["ticker"] == "PEP"
    after_first = calls["n"]
    assert after_first == 1
    second = client.get("/discover/barcode/052000328660")
    assert second.json()["result"]["ticker"] == "PEP"
    assert calls["n"] == after_first

    from app.db import SessionLocal, utcnow
    from app.models import BarcodeCache

    session = SessionLocal()
    row = session.get(BarcodeCache, "052000328660")
    assert row is not None
    assert row.status == "found"
    row.fetched_at = utcnow() - timedelta(seconds=FOUND_TTL_SECONDS - 30)
    session.commit()
    session.close()
    assert client.get("/discover/barcode/052000328660").status_code == 200
    assert calls["n"] == after_first

    session = SessionLocal()
    row = session.get(BarcodeCache, "052000328660")
    row.fetched_at = utcnow() - timedelta(seconds=FOUND_TTL_SECONDS + 5)
    session.commit()
    session.close()
    assert client.get("/discover/barcode/052000328660").json()["result"]["ticker"] == "PEP"
    assert calls["n"] == after_first + 1

    miss_before = calls["n"]
    miss = client.get("/discover/barcode/000000000000").json()
    assert miss["state"] == "not_found"
    assert miss["lookup_available"] is True
    assert miss["product_name"] is None
    assert miss["result"] is None
    assert miss["message"] == _copy()["states"]["not_found"]["barcode_unknown_title"]
    assert calls["n"] == miss_before + 3
    cached_miss = calls["n"]
    assert client.get("/discover/barcode/000000000000").json()["state"] == "not_found"
    assert calls["n"] == cached_miss

    session = SessionLocal()
    miss_row = session.get(BarcodeCache, "000000000000")
    assert miss_row.status == "miss"
    miss_row.fetched_at = utcnow() - timedelta(seconds=MISS_TTL_SECONDS + 5)
    session.commit()
    session.close()
    assert client.get("/discover/barcode/000000000000").status_code == 200
    assert calls["n"] == cached_miss + 3

    for code in ("111111111111", "222222222222"):
        before = calls["n"]
        failed = client.get(f"/discover/barcode/{code}")
        assert failed.status_code == 200, failed.text
        body = failed.json()
        assert body["state"] == "not_found"
        assert body["lookup_available"] is False
        assert body["result"] is None
        assert body["message"] == _copy()["errors"]["barcode_service_unavailable"]
        assert calls["n"] == before + 3
        session = SessionLocal()
        assert session.get(BarcodeCache, code) is None
        session.close()
        again = client.get(f"/discover/barcode/{code}")
        assert again.json()["lookup_available"] is False
        assert calls["n"] == before + 6


def test_unmapped_barcode_keeps_the_scanned_name(client, monkeypatch):
    copy = _copy()
    _install_fetcher(
        monkeypatch,
        lambda url: (
            200,
            _product("Zedunko Crunch", "Zedunko Labs", None),
        ),
    )
    body = client.get("/discover/barcode/123456789012").json()
    assert body["state"] == "not_found"
    assert body["lookup_available"] is True
    assert body["product_name"] == "Zedunko Crunch"
    assert body["scanned_brand"] == "Zedunko Labs"
    assert body["source"] == "openfoodfacts"
    assert body["result"] is None
    assert body["message"] == copy["states"]["not_found"]["barcode_with_brand_title_template"].format(
        brand="Zedunko Labs",
        product_name="Zedunko Crunch",
    )


def test_invalid_barcodes_are_rejected(client, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("invalid barcodes must not be fetched")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    for code in ("abc", "123", "123456789012345"):
        response = client.get(f"/discover/barcode/{code}")
        assert response.status_code == 400, code
        assert response.json()["code"] == "bad_request"


def test_unmocked_barcode_stays_offline(client, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("offline lookup must not call the network")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    response = client.get("/discover/barcode/052000328660")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["lookup_available"] is False
    assert body["state"] == "not_found"
    assert body["message"] == _copy()["errors"]["barcode_service_unavailable"]


def test_provider_request_sends_the_required_user_agent(monkeypatch):
    import urllib.error
    from io import BytesIO

    seen = {}

    def fake_open(request, timeout=0):
        seen["header"] = request.get_header("User-agent")
        seen["timeout"] = timeout
        seen["url"] = request.full_url
        raise urllib.error.HTTPError(
            request.full_url,
            404,
            "missing",
            hdrs=None,
            fp=BytesIO(b""),
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_open)
    from app.services.discover import http_get_json

    status, body = http_get_json(
        "https://world.openfoodfacts.org/api/v2/product/00000000.json?fields=code,product_name,brands,brand_owner",
        TIMEOUT_SECONDS,
    )
    assert status == 404
    assert body is None
    assert seen["header"] == USER_AGENT
    assert seen["timeout"] == TIMEOUT_SECONDS
    assert seen["url"].startswith("https://world.openfoodfacts.org/api/v2/product/")


def test_discover_like_outside_interests_and_swipe_like_still_rejects(client):
    user_id = _onboard(client, ["gaming"])
    omitted = client.post("/like", json={"user_id": user_id, "ticker": "PEP"})
    assert omitted.status_code == 400
    assert omitted.json()["code"] == "bad_request"
    assert omitted.json()["detail"] == OUTSIDE_INTERESTS

    explicit = client.post(
        "/like",
        json={"user_id": user_id, "ticker": "PEP", "source": "swipe"},
    )
    assert explicit.status_code == 400
    assert explicit.json()["detail"] == OUTSIDE_INTERESTS

    disliked = client.post(
        "/dislike",
        json={"user_id": user_id, "ticker": "PEP", "source": "discover"},
    )
    assert disliked.status_code == 400
    assert disliked.json()["detail"] == OUTSIDE_INTERESTS

    _set_price("PEP", 180.5)
    saved = client.post(
        "/like",
        json={"user_id": user_id, "ticker": "PEP", "source": "discover"},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["matched"] is True
    assert saved.json()["ticker"] == "PEP"

    _set_price("PEP", 999.0)
    again = client.post(
        "/like",
        json={"user_id": user_id, "ticker": "PEP", "source": "discover"},
    )
    assert again.status_code == 200

    listed = client.get("/matches", params={"user_id": user_id})
    assert listed.status_code == 200, listed.text
    match = next(item for item in listed.json()["matches"] if item["ticker"] == "PEP")
    assert match["liked_price"] == 180.5
    assert "holder_count" not in match

    missing_user = client.post(
        "/like",
        json={"user_id": "missing-user", "ticker": "PEP", "source": "discover"},
    )
    assert missing_user.status_code == 404
    missing_company = client.post(
        "/like",
        json={"user_id": user_id, "ticker": "NOPE", "source": "discover"},
    )
    assert missing_company.status_code == 404

    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    session.add(Company(ticker="OLDCO", company_name="Old Co", status="delisted"))
    session.commit()
    session.close()
    inactive = client.post(
        "/like",
        json={"user_id": user_id, "ticker": "OLDCO", "source": "discover"},
    )
    assert inactive.status_code == 400
    assert inactive.json()["code"] == "bad_request"


def test_existing_sqlite_gains_barcode_cache_without_losing_rows(tmp_path, monkeypatch):
    from app import db as dbmod
    from app.db import configure_engine, init_db, utcnow
    from app.models import Alert, BarcodeCache, Company, Dislike, Like, Match, User

    db_file = tmp_path / "legacy.db"
    url = "sqlite:///" + db_file.as_posix()
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("FUND_OFFLINE", "1")
    engine = configure_engine(url)
    try:
        Company.__table__.create(engine)
        User.__table__.create(engine)
        Like.__table__.create(engine)
        Dislike.__table__.create(engine)
        Match.__table__.create(engine)
        Alert.__table__.create(engine)
        with engine.connect() as conn:
            names = {
                row[0]
                for row in conn.exec_driver_sql(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        assert "barcode_cache" not in names
        assert "discover_finnhub_cache" not in names

        session = dbmod.SessionLocal()
        when = utcnow()
        session.add(
            Company(
                ticker="NVDA",
                company_name="NVIDIA Corporation",
                short_name="NVIDIA",
                status="active",
                current_price=210.5,
            )
        )
        session.add(
            Company(
                ticker="AMD",
                company_name="Advanced Micro Devices, Inc.",
                short_name="AMD",
                status="active",
                current_price=80.0,
            )
        )
        session.add(User(id="user-1", created_at=when))
        session.flush()
        session.add(
            Like(user_id="user-1", ticker="NVDA", created_at=when, liked_price=210.5)
        )
        session.add(Dislike(user_id="user-1", ticker="AMD", created_at=when))
        session.add(Match(user_id="user-1", ticker="NVDA", created_at=when))
        session.add(
            Alert(
                user_id="user-1",
                ticker="NVDA",
                kind="price",
                dedupe_key="price:1",
                facts="{}",
                line="NVIDIA moved.",
                created_at=when,
                seen=False,
            )
        )
        session.commit()
        session.close()

        init_db()
        init_db()

        session = dbmod.SessionLocal()
        try:
            company = session.get(Company, "NVDA")
            like = session.get(Like, ("user-1", "NVDA"))
            dislike = session.get(Dislike, ("user-1", "AMD"))
            match = session.get(Match, ("user-1", "NVDA"))
            alert = session.query(Alert).filter(Alert.user_id == "user-1").one()
            assert company.current_price == 210.5
            assert company.short_name == "NVIDIA"
            assert like.liked_price == 210.5
            assert dislike.ticker == "AMD"
            assert match.ticker == "NVDA"
            assert alert.line == "NVIDIA moved."
            assert session.get(BarcodeCache, "052000328660") is None
            columns = {
                row[1]
                for row in session.connection().exec_driver_sql(
                    "PRAGMA table_info(barcode_cache)"
                )
            }
            assert {
                "barcode",
                "status",
                "source",
                "product_name",
                "brands",
                "brand_owner",
                "fetched_at",
            } <= columns
            quote_columns = {
                row[1]
                for row in session.connection().exec_driver_sql(
                    "PRAGMA table_info(discover_finnhub_cache)"
                )
            }
            assert {
                "query_key",
                "found",
                "ticker",
                "company_name",
                "exchange",
                "industry",
                "logo_url",
                "current_price",
                "price_change_percent",
                "quote_fetched_at",
                "fetched_at",
            } <= quote_columns
        finally:
            session.close()
    finally:
        if dbmod.ENGINE is not None:
            dbmod.ENGINE.dispose()


def _set_price(ticker, price):
    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    company = session.get(Company, ticker)
    assert company is not None
    company.current_price = price
    session.commit()
    session.close()


@pytest.mark.parametrize(
    "code",
    ["052000328660", "070501051054", "611269991000"],
)
def test_barcode_user_must_exist_when_provided(client, monkeypatch, code):
    calls = _install_fetcher(monkeypatch, lambda url: (200, _product("X", "Gatorade", None)))
    missing = client.get(f"/discover/barcode/{code}", params={"user_id": "missing-user"})
    assert missing.status_code == 404
    assert missing.json()["code"] == "not_found"
    assert calls == []
