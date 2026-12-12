"""BE5-2: 10 interests, 80-stock catalog, insight copy, and cached sparklines.

Prices and Yahoo bodies below are fixtures. These tests do not call Finnhub,
Yahoo, or SEC.
"""

from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.errors import UNKNOWN_INTEREST
from app.interests import ALLOWED_INTERESTS, INTEREST_LABELS

NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 11, 13, 18, 30, tzinfo=NY)

ORIGINAL = (
    "NVDA", "AMD", "RBLX", "TTWO", "NTES", "U", "MSFT", "SONY",
    "BKNG", "ABNB", "MAR", "HLT", "DAL", "LUV", "EXPE", "UBER",
    "LYV", "SPOT", "WMG", "AAPL", "AMZN", "SIRI", "SPHR",
    "TSLA", "TM", "F", "GM", "RIVN", "RACE", "APTV", "BWA",
)
NEW = {
    "MCD": ("food_drink", "food_fast_casual"),
    "CMG": ("food_drink", "food_fast_casual"),
    "SBUX": ("food_drink", "food_fast_casual"),
    "KO": ("food_drink", "food_beverages"),
    "PEP": ("food_drink", "food_beverages"),
    "MNST": ("food_drink", "food_beverages"),
    "HSY": ("food_drink", "food_packaged_snacks"),
    "MDLZ": ("food_drink", "food_packaged_snacks"),
    "GOOGL": ("tech_ai", "tech_ai_platforms"),
    "META": ("tech_ai", "tech_ai_platforms"),
    "PLTR": ("tech_ai", "tech_ai_platforms"),
    "CRM": ("tech_ai", "tech_cloud_software"),
    "ORCL": ("tech_ai", "tech_cloud_software"),
    "ADBE": ("tech_ai", "tech_cloud_software"),
    "AVGO": ("tech_ai", "tech_chips_infra"),
    "TSM": ("tech_ai", "tech_chips_infra"),
    "ARM": ("tech_ai", "tech_chips_infra"),
    "WMT": ("retail_apparel", "retail_big_box"),
    "COST": ("retail_apparel", "retail_big_box"),
    "TGT": ("retail_apparel", "retail_big_box"),
    "HD": ("retail_apparel", "retail_home_specialty"),
    "TJX": ("retail_apparel", "retail_home_specialty"),
    "ULTA": ("retail_apparel", "retail_home_specialty"),
    "RL": ("retail_apparel", "retail_apparel_brands"),
    "GAP": ("retail_apparel", "retail_apparel_brands"),
    "NKE": ("sports_fitness", "sports_gear_apparel"),
    "LULU": ("sports_fitness", "sports_gear_apparel"),
    "ONON": ("sports_fitness", "sports_gear_apparel"),
    "DECK": ("sports_fitness", "sports_gear_apparel"),
    "PLNT": ("sports_fitness", "sports_gyms_equipment"),
    "PTON": ("sports_fitness", "sports_gyms_equipment"),
    "DKS": ("sports_fitness", "sports_retail_leagues"),
    "TKO": ("sports_fitness", "sports_retail_leagues"),
    "NFLX": ("streaming_media", "media_streaming_tv"),
    "DIS": ("streaming_media", "media_streaming_tv"),
    "CMCSA": ("streaming_media", "media_streaming_tv"),
    "FOXA": ("streaming_media", "media_entertainment_cinema"),
    "IMAX": ("streaming_media", "media_entertainment_cinema"),
    "RDDT": ("streaming_media", "media_social_digital"),
    "PINS": ("streaming_media", "media_social_digital"),
    "SNAP": ("streaming_media", "media_social_digital"),
    "LLY": ("health_wellness", "health_pharma_biotech"),
    "NVO": ("health_wellness", "health_pharma_biotech"),
    "JNJ": ("health_wellness", "health_pharma_biotech"),
    "UNH": ("health_wellness", "health_medtech_care"),
    "ISRG": ("health_wellness", "health_medtech_care"),
    "DXCM": ("health_wellness", "health_medtech_care"),
    "CVS": ("health_wellness", "health_consumer_wellness"),
    "HIMS": ("health_wellness", "health_consumer_wellness"),
}
NEW_THEMES = {
    "food_fast_casual",
    "food_beverages",
    "food_packaged_snacks",
    "tech_ai_platforms",
    "tech_cloud_software",
    "tech_chips_infra",
    "retail_big_box",
    "retail_home_specialty",
    "retail_apparel_brands",
    "sports_gear_apparel",
    "sports_gyms_equipment",
    "sports_retail_leagues",
    "media_streaming_tv",
    "media_entertainment_cinema",
    "media_social_digital",
    "health_pharma_biotech",
    "health_medtech_care",
    "health_consumer_wellness",
}
NO_BARE_ADDED = (
    "KO", "HD", "RL", "GAP", "COST", "ARM", "META", "SNAP", "DECK",
    "PINS", "DIS", "TKO", "HIMS", "PEP", "LULU", "ONON", "CRM", "IMAX",
)
PAIRS = {
    "gaming": ("NVDA", "AMD"),
    "travel": ("BKNG", "ABNB"),
    "music": ("SPOT", "AAPL"),
    "automobile": ("TSLA", "F"),
    "food_drink": ("MCD", "SBUX"),
    "tech_ai": ("GOOGL", "CRM"),
    "retail_apparel": ("WMT", "HD"),
    "sports_fitness": ("NKE", "PLNT"),
    "streaming_media": ("NFLX", "DIS"),
    "health_wellness": ("LLY", "CVS"),
}
COPY_FIELDS = (
    "short_description",
    "quarterly_summary",
    "sub_theme",
    "how_they_make_money",
    "bull_case",
    "bear_case",
)


@pytest.fixture(autouse=True)
def _reset_sparkline_spacing():
    import app.services.sparklines as sparklines

    sparklines._last_request_at = 0.0
    yield
    sparklines._last_request_at = 0.0


def _onboard(client, interests):
    response = client.post("/onboarding", json={"interests": interests})
    assert response.status_code == 200, response.text
    return response.json()["user_id"]


def _chart(closes):
    return {"chart": {"result": [{"indicators": {"quote": [{"close": closes}]}}]}}


class _Body:
    status = 200

    def __init__(self, payload):
        self._raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def _seed_rows():
    from app.seed.load_seed import SEED_PATH

    return json.loads(SEED_PATH.read_text(encoding="utf-8"))["companies"]


def _rules():
    from app.services.news import RULES_PATH

    return json.loads(RULES_PATH.read_text(encoding="utf-8"))


# --- Interests -----------------------------------------------------------------


def test_onboarding_accepts_every_canonical_interest_and_rejects_unknown(client):
    assert ALLOWED_INTERESTS == (
        "gaming",
        "travel",
        "music",
        "automobile",
        "food_drink",
        "tech_ai",
        "retail_apparel",
        "sports_fitness",
        "streaming_media",
        "health_wellness",
    )
    assert INTEREST_LABELS == (
        "Gaming",
        "Travel",
        "Music",
        "Automobile",
        "Food & Drink",
        "Tech & AI",
        "Retail & Apparel",
        "Sports & Fitness",
        "Streaming & Media",
        "Health & Wellness",
    )
    for slug in ALLOWED_INTERESTS:
        user_id = _onboard(client, [slug])
        assert user_id

    mixed = _onboard(client, ["Food_Drink", " TECH_AI ", "gaming", "gaming"])
    assert mixed

    unknown = client.post("/onboarding", json={"interests": ["crypto"]})
    assert unknown.status_code == 400
    assert unknown.json()["detail"] == UNKNOWN_INTEREST
    assert "crypto" not in unknown.text

    empty = client.post("/onboarding", json={"interests": []})
    assert empty.status_code == 400
    assert empty.json()["detail"] == "Pick at least one interest."


def test_collections_follow_the_canonical_interest_order(client, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("network call during collections")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    monkeypatch.setattr("app.routers.collections.finnhub_mode_label", lambda: "on")
    monkeypatch.setattr("app.services.collections.current_time", lambda: NOW)

    quoted = datetime(2026, 11, 13, 16, 0, tzinfo=NY)
    stored = quoted.astimezone(timezone.utc).replace(tzinfo=None)

    def setup(session):
        from app.models import Company

        for pair in PAIRS.values():
            for ticker in pair:
                company = session.get(Company, ticker)
                assert company is not None
                company.current_price = 20.0
                company.price_change_percent = 3.5
                company.latest_quote_at = stored

    from app.db import SessionLocal

    session = SessionLocal()
    try:
        setup(session)
        session.commit()
    finally:
        session.close()

    user_id = _onboard(client, list(reversed(ALLOWED_INTERESTS)))
    response = client.get("/collections", params={"user_id": user_id})
    assert response.status_code == 200, response.text
    assert [section["interest"] for section in response.json()["sections"]] == list(INTEREST_LABELS)

    partial = _onboard(client, ["health_wellness", "gaming", "food_drink"])
    partial_body = client.get("/collections", params={"user_id": partial})
    assert [section["interest"] for section in partial_body.json()["sections"]] == [
        "Gaming",
        "Food & Drink",
        "Health & Wellness",
    ]

    by_slug = client.get("/collections", params={"user_id": user_id, "interest": "food_drink"})
    assert [section["interest"] for section in by_slug.json()["sections"]] == ["Food & Drink"]
    by_label = client.get("/collections", params={"user_id": user_id, "interest": " Food & Drink "})
    assert [section["interest"] for section in by_label.json()["sections"]] == ["Food & Drink"]

    rejected = client.get("/collections", params={"user_id": user_id, "interest": "crypto"})
    assert rejected.status_code == 400
    assert rejected.json()["detail"] == UNKNOWN_INTEREST

    monkeypatch.setattr("app.routers.collections.finnhub_mode_label", lambda: "off")
    offline = client.get("/collections", params={"user_id": user_id})
    assert offline.status_code == 200
    assert offline.json()["sections"] == []


# --- Catalog -------------------------------------------------------------------


def test_seed_catalog_has_80_stocks_one_interest_and_full_copy(client):
    companies = _seed_rows()
    tickers = [row["ticker"] for row in companies]
    assert len(tickers) == 160
    assert len(set(tickers)) == 160
    assert set(ORIGINAL).isdisjoint(NEW)
    assert set(ORIGINAL) | set(NEW) < set(tickers)
    assert len(set(tickers) - set(ORIGINAL) - set(NEW)) == 80

    counts = {slug: 0 for slug in ALLOWED_INTERESTS}
    themes = set()
    for row in companies:
        assert row["status"] == "active"
        interests = row["interests"]
        assert len(interests) == 1
        interest = interests[0]["interest"]
        assert row["interest_tags"] == [interest]
        assert interest in counts
        counts[interest] += 1
        assert interests[0]["why_line"].strip()
        for field in COPY_FIELDS:
            assert isinstance(row[field], str) and row[field].strip()
        themes.add(row["sub_theme"])
        if row["ticker"] in NEW:
            assert (interest, row["sub_theme"]) == NEW[row["ticker"]]
    assert counts == {
        "gaming": 16,
        "travel": 16,
        "music": 15,
        "automobile": 16,
        "food_drink": 16,
        "tech_ai": 17,
        "retail_apparel": 16,
        "sports_fitness": 16,
        "streaming_media": 16,
        "health_wellness": 16,
    }
    assert sum(counts.values()) == 160
    assert NEW_THEMES <= themes
    assert len(NEW_THEMES) == 18

    nvda = next(row for row in companies if row["ticker"] == "NVDA")
    assert nvda["company_name"] == "NVIDIA Corporation"
    assert nvda["sub_theme"] == "gaming_chips"
    assert nvda["how_they_make_money"] == (
        "Sells AI data center chips and gaming graphics cards, plus the software tools built around them."
    )
    assert nvda["bull_case"] == (
        "AI data center chip sales more than doubled in its latest quarter to $107.6 billion."
    )
    mcd = next(row for row in companies if row["ticker"] == "MCD")
    assert mcd["interests"][0]["why_line"] == (
        "You picked Food & Drink — McDonald's is one of the world's most recognizable fast-food chains."
    )

    from app.db import SessionLocal
    from app.models import Company, CompanyInterest

    session = SessionLocal()
    stored = session.query(Company).all()
    assert {company.ticker for company in stored} == set(tickers)
    assert session.query(Company).filter(Company.status != "active").count() == 0
    assert session.query(CompanyInterest).count() == 160
    for company in stored:
        assert company.how_they_make_money
        assert company.bull_case
        assert company.bear_case
        assert company.sub_theme
        links = session.query(CompanyInterest).filter(CompanyInterest.ticker == company.ticker).all()
        assert len(links) == 1
        assert links[0].why_line.strip()
    session.close()

    rules = _rules()
    assert set(rules["aliases"]) == set(tickers)
    for ticker in NEW:
        assert rules["aliases"][ticker]
    for ticker in NO_BARE_ADDED:
        assert ticker in rules["no_bare_ticker"]
    assert rules["aliases"]["NVDA"] == ["Nvidia", "NVDA"]
    assert rules["aliases"]["KO"] == ["Coca-Cola", "Coca Cola", "Coke"]
    assert rules["aliases"]["MCD"] == ["McDonald's", "McDonalds", "MCD"]
    assert "MCD" not in rules["no_bare_ticker"]
    assert "F" in rules["no_bare_ticker"]

    user_id = _onboard(client, ["food_drink"])
    cards = client.get("/cards", params={"user_id": user_id, "limit": 50})
    assert cards.status_code == 200, cards.text
    body = cards.json()["cards"]
    food = {row["ticker"] for row in companies if row["interests"][0]["interest"] == "food_drink"}
    assert {card["ticker"] for card in body} == food
    for card in body:
        assert card["interest"] == "food_drink"
        assert card["how_they_make_money"]
        assert card["bull_case"]
        assert card["bear_case"]
        assert card["sparkline_points"] == []


def test_quote_ttl_is_ten_minutes_and_the_throttle_stays():
    from app.services.finnhub import DEFAULT_MIN_INTERVAL_SEC, TTL_QUOTE
    from app.services.sparklines import DEFAULT_CACHE_DIR, MIN_INTERVAL_SEC, TTL_SECONDS

    assert TTL_QUOTE == 600
    assert DEFAULT_MIN_INTERVAL_SEC == 1.1
    assert TTL_SECONDS == 43200
    assert MIN_INTERVAL_SEC == 0.35
    repo_root = Path(__file__).resolve().parents[2]
    gitignore = (repo_root / ".gitignore").read_text(encoding="utf-8")
    assert "backend/cache/" in gitignore
    assert DEFAULT_CACHE_DIR.as_posix().endswith("backend/cache/sparklines")
    relative = DEFAULT_CACHE_DIR.relative_to(repo_root).as_posix()
    assert relative.startswith("backend/cache/")


# --- Migration -----------------------------------------------------------------


def test_pre_m5_database_gains_columns_and_keeps_user_rows(tmp_path, monkeypatch):
    db_file = tmp_path / "pre_m5.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        """
        CREATE TABLE companies (
            ticker VARCHAR(32) NOT NULL PRIMARY KEY,
            company_name VARCHAR(255) NOT NULL,
            short_name TEXT,
            sub_theme VARCHAR(64),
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
        """
        CREATE TABLE users (
            id VARCHAR(64) NOT NULL PRIMARY KEY,
            created_at DATETIME
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE user_interests (
            user_id VARCHAR(64) NOT NULL,
            interest VARCHAR(32) NOT NULL,
            PRIMARY KEY (user_id, interest),
            FOREIGN KEY(user_id) REFERENCES users (id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE likes (
            user_id VARCHAR(64) NOT NULL,
            ticker VARCHAR(32) NOT NULL,
            created_at DATETIME,
            liked_price FLOAT,
            PRIMARY KEY (user_id, ticker),
            FOREIGN KEY(user_id) REFERENCES users (id),
            FOREIGN KEY(ticker) REFERENCES companies (ticker)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE dislikes (
            user_id VARCHAR(64) NOT NULL,
            ticker VARCHAR(32) NOT NULL,
            created_at DATETIME,
            PRIMARY KEY (user_id, ticker),
            FOREIGN KEY(user_id) REFERENCES users (id),
            FOREIGN KEY(ticker) REFERENCES companies (ticker)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE matches (
            user_id VARCHAR(64) NOT NULL,
            ticker VARCHAR(32) NOT NULL,
            created_at DATETIME,
            PRIMARY KEY (user_id, ticker),
            FOREIGN KEY(user_id) REFERENCES users (id),
            FOREIGN KEY(ticker) REFERENCES companies (ticker)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE earnings_calendar (
            ticker VARCHAR(32) NOT NULL PRIMARY KEY,
            report_date VARCHAR(32),
            hour VARCHAR(16),
            fetched_at DATETIME,
            FOREIGN KEY(ticker) REFERENCES companies (ticker)
        )
        """
    )
    conn.executemany(
        "INSERT INTO companies (ticker, company_name, status) VALUES (?, ?, 'active')",
        [(ticker, ticker) for ticker in ORIGINAL],
    )
    conn.execute(
        """
        UPDATE companies
        SET company_name = 'OLD NVIDIA',
            holder_count = 7,
            current_price = 210.5,
            price_change_percent = 1.5,
            latest_quote_at = '2026-11-01 15:00:00',
            latest_news_headline = 'Cached headline stays',
            latest_news_summary = 'Cached summary stays',
            latest_news_date = '2026-11-01',
            latest_news_source = 'Example Wire',
            latest_news_url = 'https://example.com/nvda',
            logo_url = 'https://example.com/nvda.png'
        WHERE ticker = 'NVDA'
        """
    )
    conn.execute("INSERT INTO users (id, created_at) VALUES ('pre-m5-user', '2026-11-01 15:00:00')")
    conn.execute(
        "INSERT INTO user_interests (user_id, interest) VALUES ('pre-m5-user', 'gaming')"
    )
    conn.execute(
        """
        INSERT INTO likes (user_id, ticker, created_at, liked_price)
        VALUES ('pre-m5-user', 'NVDA', '2026-11-01 15:00:00', 188.25)
        """
    )
    conn.execute(
        """
        INSERT INTO dislikes (user_id, ticker, created_at)
        VALUES ('pre-m5-user', 'AMD', '2026-11-02 15:00:00')
        """
    )
    conn.execute(
        """
        INSERT INTO matches (user_id, ticker, created_at)
        VALUES ('pre-m5-user', 'NVDA', '2026-11-01 15:00:00')
        """
    )
    conn.execute(
        """
        INSERT INTO earnings_calendar (ticker, report_date, hour, fetched_at)
        VALUES ('NVDA', '2026-12-18', 'amc', '2026-11-01 12:00:00')
        """
    )
    conn.commit()
    conn.close()

    def column_names():
        check = sqlite3.connect(db_file)
        try:
            return [row[1] for row in check.execute("PRAGMA table_info(companies)")]
        finally:
            check.close()

    before = column_names()
    for name in ("how_they_make_money", "bull_case", "bear_case", "sparkline_json", "sparkline_updated_at"):
        assert name not in before

    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + db_file.resolve().as_posix())
    monkeypatch.setenv("FINNHUB_API_KEY", "")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "0")
    monkeypatch.setenv("FUN_D_SPARKLINE_LIVE", "0")
    monkeypatch.setenv("SEC_USER_AGENT", "")
    monkeypatch.delenv("FUND_COLLAB_SIGNALS", raising=False)

    def boom(*_args, **_kwargs):
        raise AssertionError("network call during startup migration")

    monkeypatch.setattr("urllib.request.urlopen", boom)

    from app.main import create_app

    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200
        from app.db import SessionLocal, init_db
        from app.models import Company, CompanyInterest, Dislike, Like, Match, User
        from app.seed.load_seed import load_seed

        init_db()
        names = column_names()
        for name in ("how_they_make_money", "bull_case", "bear_case", "sparkline_json", "sparkline_updated_at"):
            assert names.count(name) == 1

        session = SessionLocal()
        nvda = session.get(Company, "NVDA")
        assert nvda.holder_count == 7
        assert nvda.current_price == 210.5
        assert nvda.price_change_percent == 1.5
        assert nvda.latest_news_headline == "Cached headline stays"
        assert nvda.latest_news_url == "https://example.com/nvda"
        assert nvda.logo_url == "https://example.com/nvda.png"
        assert nvda.company_name == "NVIDIA Corporation"
        assert nvda.how_they_make_money.startswith("Sells AI data center chips")
        assert nvda.sub_theme == "gaming_chips"
        assert session.query(Company).count() == 160
        filled = session.query(Company).filter(Company.how_they_make_money.isnot(None)).count()
        assert filled == 160
        for ticker in NEW:
            company = session.get(Company, ticker)
            assert company is not None
            assert company.status == "active"
            assert (company.sub_theme and company.how_they_make_money and company.bull_case and company.bear_case)
            links = session.query(CompanyInterest).filter(CompanyInterest.ticker == ticker).all()
            assert len(links) == 1
            assert links[0].interest == NEW[ticker][0]
        assert session.get(User, "pre-m5-user") is not None
        like = session.get(Like, ("pre-m5-user", "NVDA"))
        assert like is not None
        assert like.liked_price == 188.25
        assert session.get(Dislike, ("pre-m5-user", "AMD")) is not None
        assert session.get(Match, ("pre-m5-user", "NVDA")) is not None
        from app.models import EarningsCalendar

        calendar = session.get(EarningsCalendar, "NVDA")
        assert calendar.report_date == "2026-12-18"
        assert calendar.hour == "amc"
        nvda.sparkline_json = "[9.5,8.5]"
        nvda.sparkline_updated_at = datetime(2026, 11, 1, 12, 0, 0)
        session.commit()
        session.close()

        assert load_seed() == 160
        session = SessionLocal()
        kept = session.get(Company, "NVDA")
        assert kept.holder_count == 7
        assert kept.current_price == 210.5
        assert kept.latest_news_headline == "Cached headline stays"
        assert kept.sparkline_json == "[9.5,8.5]"
        assert kept.how_they_make_money.startswith("Sells AI data center chips")
        assert session.get(Like, ("pre-m5-user", "NVDA")).liked_price == 188.25
        assert session.query(CompanyInterest).count() == 160
        session.close()

        listed = client.get("/matches", params={"user_id": "pre-m5-user"})
        assert listed.status_code == 200, listed.text
        match = listed.json()["matches"][0]
        assert match["ticker"] == "NVDA"
        assert match["liked_price"] == 188.25
        assert match["how_they_make_money"].startswith("Sells AI data center chips")
        assert match["bull_case"]
        assert match["bear_case"]

    raw = sqlite3.connect(db_file)
    try:
        liked = raw.execute(
            "SELECT liked_price FROM likes WHERE user_id = 'pre-m5-user' AND ticker = 'NVDA'"
        ).fetchone()
        assert liked == (188.25,)
        assert raw.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        assert raw.execute("SELECT COUNT(*) FROM dislikes").fetchone()[0] == 1
        assert raw.execute("SELECT COUNT(*) FROM matches").fetchone()[0] == 1
    finally:
        raw.close()
    assert column_names().count("sparkline_json") == 1


# --- Sparklines ----------------------------------------------------------------


def test_yahoo_parser_keeps_real_closes_and_drops_the_rest():
    from app.services.sparklines import parse_yahoo_chart

    closes = [float(number) for number in range(1, 26)]
    parsed = parse_yahoo_chart(_chart(closes))
    assert parsed == [float(number) for number in range(4, 26)]
    assert parsed[0] < parsed[-1]

    mixed = parse_yahoo_chart(
        _chart([10.126, None, 0, -3, "5", True, float("nan"), float("inf"), 10.124, None])
    )
    assert mixed == [10.13, 10.12]

    assert parse_yahoo_chart(_chart([1, None, 2, None, 3])) == [1.0, 2.0, 3.0]
    assert parse_yahoo_chart(_chart([None, 0, -1, 4])) is None
    assert parse_yahoo_chart(_chart([5])) is None
    assert parse_yahoo_chart(_chart([])) is None
    assert parse_yahoo_chart({}) is None
    assert parse_yahoo_chart({"chart": {"error": {"description": "missing"}}}) is None
    assert parse_yahoo_chart({"chart": {"result": []}}) is None
    assert parse_yahoo_chart("nope") is None


def test_yahoo_fetch_uses_the_chart_url_and_fails_soft(monkeypatch):
    import app.services.sparklines as sparklines

    seen = {}

    def fake_open(request, timeout=0):
        seen["url"] = request.full_url
        seen["agent"] = request.get_header("User-agent")
        seen["timeout"] = timeout
        return _Body(_chart([1.5, 2.25, 3]))

    monkeypatch.setattr(sparklines.urllib.request, "urlopen", fake_open)
    assert sparklines.fetch_yahoo_chart("nvda") == [1.5, 2.25, 3.0]
    assert seen["url"] == (
        "https://query1.finance.yahoo.com/v8/finance/chart/NVDA?range=1mo&interval=1d"
    )
    assert seen["agent"] == "Mozilla/5.0"
    assert seen["timeout"] == 10

    def broken(request, timeout=10):
        raise sparklines.urllib.error.URLError("down")

    monkeypatch.setattr(sparklines.urllib.request, "urlopen", broken)
    assert sparklines.fetch_yahoo_chart("NVDA") is None

    def bad_json(request, timeout=10):
        return _Body(b"not-json")

    monkeypatch.setattr(sparklines.urllib.request, "urlopen", bad_json)
    assert sparklines.fetch_yahoo_chart("NVDA") is None

    def short(request, timeout=10):
        return _Body(_chart([1.0, None]))

    monkeypatch.setattr(sparklines.urllib.request, "urlopen", short)
    assert sparklines.fetch_yahoo_chart("NVDA") is None


def test_yahoo_requests_stay_a_third_of_a_second_apart(monkeypatch):
    import app.services.sparklines as sparklines

    slept = []
    monkeypatch.setattr(sparklines.time, "sleep", lambda seconds: slept.append(seconds))
    sparklines._last_request_at = sparklines.time.monotonic()

    def fake_open(request, timeout=10):
        return _Body(_chart([1.0, 2.0]))

    monkeypatch.setattr(sparklines.urllib.request, "urlopen", fake_open)
    assert sparklines.fetch_yahoo_chart("AMD") == [1.0, 2.0]
    assert slept
    assert slept[0] == pytest.approx(0.35, abs=0.05)


def test_sparkline_cache_and_live_flag(client, monkeypatch, tmp_path):
    import app.services.sparklines as sparklines
    from app.db import SessionLocal
    from app.models import Company
    from app.services.sparklines import points_for_card, refresh_sparklines

    calls = []

    def fake_open(request, timeout=10):
        calls.append(request.full_url)
        return _Body(_chart([4.0, 5.5, 6.25]))

    monkeypatch.setattr(sparklines.urllib.request, "urlopen", fake_open)
    monkeypatch.setenv("FINNHUB_API_KEY", "dummy-key")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "1")
    monkeypatch.delenv("FUN_D_SPARKLINE_LIVE", raising=False)

    refresh_sparklines(["NVDA"], cache_dir=tmp_path)
    assert calls == [
        "https://query1.finance.yahoo.com/v8/finance/chart/NVDA?range=1mo&interval=1d"
    ]
    session = SessionLocal()
    stored = session.get(Company, "NVDA")
    assert json.loads(stored.sparkline_json) == [4.0, 5.5, 6.25]
    assert stored.sparkline_updated_at is not None
    session.close()

    def boom(request, timeout=10):
        raise AssertionError("cache hit should not call Yahoo")

    monkeypatch.setattr(sparklines.urllib.request, "urlopen", boom)
    refresh_sparklines(["NVDA"], cache_dir=tmp_path)

    cache_path = tmp_path / "NVDA.json"
    payload = json.loads(cache_path.read_text(encoding="utf-8"))
    payload["expires_at"] = 0
    cache_path.write_text(json.dumps(payload), encoding="utf-8")

    def fail(request, timeout=10):
        calls.append("failed")
        raise sparklines.urllib.error.HTTPError(request.full_url, 500, "nope", hdrs=None, fp=None)

    monkeypatch.setattr(sparklines.urllib.request, "urlopen", fail)
    refresh_sparklines(["NVDA"], cache_dir=tmp_path)
    session = SessionLocal()
    kept = session.get(Company, "NVDA")
    assert json.loads(kept.sparkline_json) == [4.0, 5.5, 6.25]
    session.close()
    assert "failed" in calls
    assert json.loads(cache_path.read_text(encoding="utf-8"))["points"] == [4.0, 5.5, 6.25]

    def one_point(request, timeout=10):
        return _Body(_chart([9.0]))

    monkeypatch.setattr(sparklines.urllib.request, "urlopen", one_point)
    refresh_sparklines(["NVDA"], cache_dir=tmp_path)
    session = SessionLocal()
    still = session.get(Company, "NVDA")
    assert json.loads(still.sparkline_json) == [4.0, 5.5, 6.25]
    session.close()

    monkeypatch.setenv("FUN_D_SPARKLINE_LIVE", "0")

    def disabled(request, timeout=10):
        raise AssertionError("FUN_D_SPARKLINE_LIVE=0 must not call Yahoo")

    monkeypatch.setattr(sparklines.urllib.request, "urlopen", disabled)
    monkeypatch.setattr("urllib.request.urlopen", disabled)
    refresh_sparklines(["AMD"], cache_dir=tmp_path)
    from app.services import live as live_mod

    monkeypatch.setattr(live_mod.FinnhubClient, "get_quote", lambda *_a, **_k: {"c": 0})
    monkeypatch.setattr(live_mod.FinnhubClient, "get_company_news", lambda *_a, **_k: [])
    monkeypatch.setattr(live_mod.FinnhubClient, "get_profile", lambda *_a, **_k: {})
    monkeypatch.setattr(
        live_mod.FinnhubClient,
        "get_earnings_calendar",
        lambda *_a, **_k: {"earningsCalendar": []},
    )
    live_mod._client = None
    live_mod.refresh_passes(["AMD"])

    monkeypatch.delenv("FUN_D_SPARKLINE_LIVE", raising=False)
    monkeypatch.setenv("FINNHUB_API_KEY", "")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "0")
    refresh_sparklines(["AMD"], cache_dir=tmp_path)

    assert points_for_card(None) == []
    assert points_for_card("not-json") == []
    assert points_for_card("[1]") == []
    assert points_for_card("[1, 0, null, 2.5]") == [1.0, 2.5]
    assert points_for_card("[1.5, 2.25, 3]") == [1.5, 2.25, 3.0]


def test_cards_and_matches_return_cached_sparklines_without_the_network(client, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("card read must not call the network")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    monkeypatch.setattr("app.services.sparklines.urllib.request.urlopen", boom)
    monkeypatch.setenv("FINNHUB_API_KEY", "dummy-key")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "1")
    monkeypatch.delenv("FUN_D_SPARKLINE_LIVE", raising=False)

    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    company = session.get(Company, "NVDA")
    company.sparkline_json = json.dumps([10.5, 11.0, 12.25])
    session.commit()
    session.close()

    user_id = _onboard(client, ["gaming"])
    cards = client.get("/cards", params={"user_id": user_id, "limit": 50})
    assert cards.status_code == 200, cards.text
    nvidia = next(card for card in cards.json()["cards"] if card["ticker"] == "NVDA")
    assert nvidia["sparkline_points"] == [10.5, 11.0, 12.25]
    assert nvidia["how_they_make_money"]
    blank = next(card for card in cards.json()["cards"] if card["ticker"] == "AMD")
    assert blank["sparkline_points"] == []

    liked = client.post("/like", json={"user_id": user_id, "ticker": "NVDA"})
    assert liked.status_code == 200, liked.text
    matches = client.get("/matches", params={"user_id": user_id})
    assert matches.status_code == 200, matches.text
    match = matches.json()["matches"][0]
    assert match["sparkline_points"] == [10.5, 11.0, 12.25]
    assert match["bull_case"]
    assert match["bear_case"]
    assert "liked_price" in match

    session = SessionLocal()
    company = session.get(Company, "NVDA")
    company.sparkline_json = "[1]"
    session.commit()
    session.close()
    hidden = client.get("/matches", params={"user_id": user_id})
    assert hidden.json()["matches"][0]["sparkline_points"] == []

    collections = client.get("/collections", params={"user_id": user_id})
    assert collections.status_code == 200
