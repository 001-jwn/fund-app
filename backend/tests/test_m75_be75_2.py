"""BE7.5-2: 160 curated stocks, news rules, brand directory, and seed upgrade.

Prices below are fixtures. These tests do not call Finnhub, Yahoo, or SEC.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.interests import ALLOWED_INTERESTS

SEED_PATH = Path(__file__).resolve().parents[1] / "app" / "seed" / "seed_companies.json"
RULES_PATH = Path(__file__).resolve().parents[1] / "app" / "seed" / "news_match_rules.json"
DIRECTORY_PATH = Path(__file__).resolve().parents[1] / "app" / "seed" / "brand_directory.json"
DIRECTORY_SHA256 = "fcc68803e5b22ba0f0e1d3b96baefb708bc70b1fff83ebbb7c9c7f13c75db2bf"
EXAMPLES = ("CELH", "DPZ", "SHOP", "PG", "SONO", "HMC", "AAL", "LOGI", "DUOL", "GRMN")
COPY_FIELDS = (
    "short_description",
    "quarterly_summary",
    "how_they_make_money",
    "bull_case",
    "bear_case",
)
# The catalog before this expansion was 8 per interest except Music (7) and
# Tech & AI (9). Those rows stay on their original interest.
EXPECTED_COUNTS = {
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


def _companies() -> list[dict]:
    return json.loads(SEED_PATH.read_text(encoding="utf-8"))["companies"]


def test_seed_has_160_curated_companies_and_required_fields():
    payload = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    companies = payload["companies"]
    tickers = [row["ticker"] for row in companies]
    assert payload["unique_ticker_count"] == 160
    assert len(tickers) == 160
    assert len(set(tickers)) == 160
    assert "sparkline" not in json.dumps({key: payload[key] for key in payload if key != "companies"})

    counts = {slug: 0 for slug in ALLOWED_INTERESTS}
    seen: set[str] = set()
    for row in companies:
        ticker = row["ticker"]
        assert ticker not in seen
        seen.add(ticker)
        assert row["status"] == "active"
        assert "sparkline_json" not in row
        assert "sparkline_points" not in row
        interests = row["interests"]
        assert len(interests) == 1
        interest = interests[0]["interest"]
        assert interest in counts
        assert row["interest_tags"] == [interest]
        why_line = interests[0]["why_line"]
        assert isinstance(why_line, str) and why_line.strip()
        counts[interest] += 1
        for field in COPY_FIELDS:
            assert isinstance(row[field], str) and row[field].strip()
        assert "logo_url" in row
        assert isinstance(row["sub_theme"], str) and row["sub_theme"].strip()
        assert isinstance(row["content_sources"], list) and row["content_sources"]
    assert counts == EXPECTED_COUNTS
    assert sum(counts.values()) == 160

    nvda = next(row for row in companies if row["ticker"] == "NVDA")
    assert nvda["company_name"] == "NVIDIA Corporation"
    assert nvda["sub_theme"] == "gaming_chips"
    assert nvda["interests"][0]["interest"] == "gaming"
    assert nvda["bull_case"] == (
        "AI data center chip sales more than doubled in its latest quarter to $107.6 billion."
    )
    assert nvda["logo_url"] is None

    logi = next(row for row in companies if row["ticker"] == "LOGI")
    assert logi["company_name"] == "Logitech International S.A."
    assert logi["short_name"] == "Logitech"
    assert logi["sub_theme"] == "gaming_hardware"
    assert logi["exchange"] == "SWISS EXCHANGE"
    assert logi["logo_url"] == (
        "https://static2.finnhub.io/file/publicdatany/finnhubimage/stock_logo/LOGN.SW.png"
    )
    assert logi["last_quarter_date"] == "2026-09-30"
    assert logi["interests"][0]["why_line"].startswith("You picked Gaming —")
    assert logi["content_sources"] == [
        "https://www.sec.gov/Archives/edgar/data/1032975/000103297526000063/logi-20260930.htm"
    ]
    added = companies[80:]
    assert [row["ticker"] for row in added][0] == "LOGI"
    assert len(added) == 80
    assert all(isinstance(row["logo_url"], str) and row["logo_url"].startswith("https://") for row in added)


def test_upgrade_from_80_preserves_users_likes_matches_and_promotes_curated(tmp_path, monkeypatch):
    companies = _companies()
    previous = [row["ticker"] for row in companies[:80]]
    added = [row["ticker"] for row in companies[80:]]
    assert previous[0] == "NVDA"
    assert "CELH" in added
    assert set(previous).isdisjoint(added)

    db_file = tmp_path / "eighty.db"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + db_file.resolve().as_posix())
    monkeypatch.setenv("FINNHUB_API_KEY", "")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "0")
    monkeypatch.setenv("FUN_D_SPARKLINE_LIVE", "0")
    monkeypatch.setenv("FUND_OFFLINE", "1")
    monkeypatch.setenv("SEC_USER_AGENT", "")
    monkeypatch.delenv("FUND_COLLAB_SIGNALS", raising=False)

    def boom(*_args, **_kwargs):
        raise AssertionError("network call during seed upgrade")

    monkeypatch.setattr("urllib.request.urlopen", boom)

    from app.db import configure_engine, init_db
    from app.seed.load_seed import load_seed

    configure_engine()
    init_db()

    from app.db import ENGINE, SessionLocal
    from app.models import Company, CompanyInterest, Dislike, Like, Match, User

    session = SessionLocal()
    for ticker in previous:
        session.add(Company(ticker=ticker, company_name=f"Old {ticker}", status="active"))
    session.flush()
    nvda = session.get(Company, "NVDA")
    nvda.company_name = "OLD NVIDIA"
    nvda.current_price = 210.5
    nvda.logo_url = "https://example.com/nvda.png"
    nvda.latest_news_headline = "Cached headline stays"
    session.add(User(id="upgrade-user"))
    session.flush()
    session.add(Like(user_id="upgrade-user", ticker="NVDA", liked_price=188.25))
    session.add(Match(user_id="upgrade-user", ticker="NVDA"))
    session.add(Dislike(user_id="upgrade-user", ticker="AMD"))
    session.add(
        Company(
            ticker="CELH",
            company_name="Discover Celsius",
            status="active",
            is_curated=False,
        )
    )
    session.add(
        Company(
            ticker="ZZZZ",
            company_name="Not In Catalog",
            status="active",
            is_curated=False,
        )
    )
    session.flush()
    session.add(Like(user_id="upgrade-user", ticker="CELH", liked_price=42.0))
    session.add(Match(user_id="upgrade-user", ticker="CELH"))
    session.commit()
    session.close()

    assert load_seed() == 160
    session = SessionLocal()
    assert session.query(Company).count() == 161
    assert {row.ticker for row in session.query(Company.ticker).all()} == set(previous) | set(added) | {"ZZZZ"}
    kept = session.get(Company, "NVDA")
    assert kept.company_name == "NVIDIA Corporation"
    assert kept.current_price == 210.5
    assert kept.logo_url == "https://example.com/nvda.png"
    assert kept.latest_news_headline == "Cached headline stays"
    assert kept.how_they_make_money.startswith("Sells AI data center chips")
    celh = session.get(Company, "CELH")
    assert celh.company_name != "Discover Celsius"
    assert celh.short_description
    assert celh.bull_case and celh.bear_case and celh.how_they_make_money
    assert session.query(CompanyInterest).filter(CompanyInterest.ticker == "CELH").count() == 1
    assert session.get(User, "upgrade-user") is not None
    assert session.get(Like, ("upgrade-user", "NVDA")).liked_price == 188.25
    assert session.get(Like, ("upgrade-user", "CELH")).liked_price == 42.0
    assert session.get(Match, ("upgrade-user", "NVDA")) is not None
    assert session.get(Match, ("upgrade-user", "CELH")) is not None
    assert session.get(Dislike, ("upgrade-user", "AMD")) is not None
    assert session.query(CompanyInterest).count() == 160
    for ticker in added:
        assert session.get(Company, ticker) is not None
    session.close()

    raw = sqlite3.connect(db_file)
    try:
        flags = dict(raw.execute("SELECT ticker, is_curated FROM companies").fetchall())
    finally:
        raw.close()
    assert flags["CELH"] == 1
    assert flags["NVDA"] == 1
    assert flags["ZZZZ"] == 0

    assert load_seed() == 160
    raw = sqlite3.connect(db_file)
    try:
        flags = dict(raw.execute("SELECT ticker, is_curated FROM companies").fetchall())
        assert raw.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 161
        assert raw.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        assert raw.execute("SELECT COUNT(*) FROM likes").fetchone()[0] == 2
        assert raw.execute("SELECT COUNT(*) FROM matches").fetchone()[0] == 2
    finally:
        raw.close()
    assert flags["CELH"] == 1
    assert flags["ZZZZ"] == 0

    from app.main import create_app

    with TestClient(create_app()) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["companies_seeded"] == 160
        assert health.json()["db_backend"] == "sqlite"

    ENGINE.dispose()


def test_health_companies_seeded_ignores_discover_saves(client, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("network call during discover like")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    user_id = client.post("/onboarding", json={"interests": ["gaming"]}).json()["user_id"]
    first = client.get("/health")
    assert first.status_code == 200
    assert first.json()["companies_seeded"] == 160

    saved = client.post(
        "/like",
        json={"user_id": user_id, "ticker": "wen", "source": "discover", "current_price": 18.5},
    )
    assert saved.status_code == 200, saved.text

    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    try:
        wendy = session.get(Company, "WEN")
        assert wendy is not None
        assert wendy.is_curated is False
        assert wendy.status == "active"
        assert session.query(Company).count() == 161
        assert session.query(Company).filter(Company.is_curated.is_(True)).count() == 160
    finally:
        session.close()

    again = client.get("/health")
    assert again.json()["companies_seeded"] == 160


def test_brand_directory_covers_160_catalog_tickers():
    raw = DIRECTORY_PATH.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == DIRECTORY_SHA256
    directory = json.loads(raw)
    assert directory["version"] == "2.1"
    assert directory["stats"]["total_entries"] == 1583
    assert directory["stats"]["catalog_public_unique_tickers"] == 160
    catalog = {
        entry["ticker"]
        for entry in directory["entries"]
        if entry["ownership"] == "catalog_public"
    }
    seed = {row["ticker"] for row in _companies()}
    assert catalog == seed
    assert len(catalog) == 160
    for ticker in EXAMPLES:
        owners = {
            entry["ownership"]
            for entry in directory["entries"]
            if entry.get("ticker") == ticker
        }
        assert owners == {"catalog_public"}


def test_news_match_rules_cover_all_160_tickers():
    rules = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    seed = [row["ticker"] for row in _companies()]
    assert set(rules["aliases"]) == set(seed)
    assert len(rules["aliases"]) == 160
    assert rules["aliases"]["NVDA"] == ["Nvidia", "NVDA"]
    assert rules["aliases"]["LOGI"] == ["logitech", "logitech g", "astro gaming", "blue microphones"]
    bare = set(rules["no_bare_ticker"])
    for ticker in ("F", "IMAX", "H", "SE", "PG", "SONO", "LYFT", "XYZ"):
        assert ticker in bare
    assert "NVDA" not in bare
    assert "MCD" not in bare
