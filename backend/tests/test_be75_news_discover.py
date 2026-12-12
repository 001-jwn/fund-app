"""BE7.5: sentence-safe news snippets and Discover likes that become matches.

No Finnhub key and no network. Prices below are fixtures.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from app.errors import COMPANY_NOT_FOUND, INVALID_TICKER, PRIVATE_COMPANY
from app.schemas import CardOut, MatchOut
from app.services.news import clean_summary, trim_summary_to_complete_sentence

PUBLISHED = datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc)
PUBLISHED_UNIX = PUBLISHED.timestamp()
PUBLISHED_TEXT = "2026-12-11T15:30:00Z"


def _onboard(client, interests):
    response = client.post("/onboarding", json={"interests": interests})
    assert response.status_code == 200, response.text
    return response.json()["user_id"]


def _block_network(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("network call")

    monkeypatch.setattr("urllib.request.urlopen", boom)


def test_trim_keeps_the_last_complete_sentence_and_drops_fragments():
    assert trim_summary_to_complete_sentence(None) is None
    assert trim_summary_to_complete_sentence("   ") is None
    assert trim_summary_to_complete_sentence("The company said it would") is None
    assert trim_summary_to_complete_sentence("Revenue rose...") is None
    assert trim_summary_to_complete_sentence("Revenue rose…") is None

    assert (
        trim_summary_to_complete_sentence(
            "Apple reported record revenue. The company also said The"
        )
        == "Apple reported record revenue."
    )
    assert (
        trim_summary_to_complete_sentence(
            "Apple reported record revenue. The company also said..."
        )
        == "Apple reported record revenue."
    )
    assert (
        trim_summary_to_complete_sentence(
            "Officials at Acme Inc. said the U.S. market grew $3.5B, or 2.4%. More is coming and The"
        )
        == "Officials at Acme Inc. said the U.S. market grew $3.5B, or 2.4%."
    )
    assert (
        trim_summary_to_complete_sentence(
            "Dr. Smith joined in Jan. and left in Dec. The board approved it. The"
        )
        == "Dr. Smith joined in Jan. and left in Dec. The board approved it."
    )
    assert trim_summary_to_complete_sentence("It was A vs. B in the final. The") == (
        "It was A vs. B in the final."
    )
    assert trim_summary_to_complete_sentence("Demand rose in the U.S.") == "Demand rose in the U.S."
    assert (
        trim_summary_to_complete_sentence('He said "Sales rose." The rest was cut at The')
        == 'He said "Sales rose."'
    )
    assert (
        trim_summary_to_complete_sentence("Costs fell (see the note). The next part was The")
        == "Costs fell (see the note)."
    )
    assert (
        trim_summary_to_complete_sentence("Wow! Really? Yes and then The")
        == "Wow! Really?"
    )
    long_tail = "Sales rose. " + ("word " * 80) + "cut off"
    assert trim_summary_to_complete_sentence(long_tail, max_chars=240) == "Sales rose."
    assert trim_summary_to_complete_sentence("A" * 250 + ".", max_chars=240) is None
    assert (
        trim_summary_to_complete_sentence("Sales rose this quarter and then the company said ", max_chars=40)
        is None
    )
    assert clean_summary("The company said it would expand production soon", "A headline") is None
    kept = clean_summary(
        "Roblox daily users rose. The rest of the note was cut at The",
        "Roblox posts its quarter",
    )
    assert kept == "Roblox daily users rose."


def test_cards_and_matches_expose_news_metadata_and_hide_it_when_unavailable(client):
    from app.db import SessionLocal
    from app.models import Company

    user_id = _onboard(client, ["gaming"])
    cards = client.get("/cards", params={"user_id": user_id, "limit": 50})
    assert cards.status_code == 200, cards.text
    nvidia = next(card for card in cards.json()["cards"] if card["ticker"] == "NVDA")
    assert nvidia["news_available"] is False
    assert nvidia["latest_news_summary"] is None
    assert nvidia["latest_news_source"] is None
    assert nvidia["latest_news_url"] is None
    assert nvidia["latest_news_published_at"] is None
    assert nvidia["is_curated"] is True
    assert CardOut.model_fields["latest_news_source"].default is None
    assert CardOut.model_fields["latest_news_url"].default is None
    assert CardOut.model_fields["latest_news_published_at"].default is None
    assert CardOut.model_fields["is_curated"].default is True
    assert set(MatchOut.model_fields) == set(CardOut.model_fields) | {
        "matched_at",
        "liked_price",
        "pct_since_liked",
    }

    session = SessionLocal()
    company = session.get(Company, "NVDA")
    assert company is not None
    company.latest_news_headline = "NVIDIA reported a new chip"
    company.latest_news_summary = (
        "NVIDIA reported record sales. The company also said The"
    )
    company.latest_news_date = "2026-12-11"
    company.latest_news_source = "  Example Wire  "
    company.latest_news_url = "https://example.com/nvda-news"
    company.latest_news_unix = PUBLISHED_UNIX
    company.current_price = 100.0
    company.price_change_percent = 1.5
    company.latest_quote_at = datetime(2026, 12, 11, 15, 0)
    session.commit()
    session.close()

    liked = client.post("/like", json={"user_id": user_id, "ticker": "NVDA"})
    assert liked.status_code == 200, liked.text

    cards = client.get("/cards", params={"user_id": user_id, "limit": 50})
    shown = next(card for card in cards.json()["cards"] if card["ticker"] == "AMD")
    assert shown["is_curated"] is True

    session = SessionLocal()
    session.get(Company, "NVDA").current_price = 110.0
    session.commit()
    session.close()

    listed = client.get("/matches", params={"user_id": user_id})
    assert listed.status_code == 200, listed.text
    match = next(item for item in listed.json()["matches"] if item["ticker"] == "NVDA")
    assert match["news_available"] is True
    assert match["latest_news_summary"] == "NVIDIA reported record sales."
    assert match["latest_news_source"] == "Example Wire"
    assert match["latest_news_url"] == "https://example.com/nvda-news"
    assert match["latest_news_published_at"] == PUBLISHED_TEXT
    assert match["is_curated"] is True
    assert match["liked_price"] == 100.0
    assert match["current_price"] == 110.0
    assert match["pct_since_liked"] == 10.0

    session = SessionLocal()
    company = session.get(Company, "NVDA")
    company.latest_news_headline = "__no_recent_company_news__"
    company.latest_news_summary = "NVIDIA reported record sales. This must not show."
    company.latest_news_source = "Example Wire"
    company.latest_news_url = "https://example.com/nvda-news"
    company.latest_news_unix = PUBLISHED_UNIX
    session.commit()
    session.close()

    hidden = client.get("/matches", params={"user_id": user_id})
    match = next(item for item in hidden.json()["matches"] if item["ticker"] == "NVDA")
    assert match["news_available"] is False
    assert match["latest_news_summary"] is None
    assert match["latest_news_source"] is None
    assert match["latest_news_url"] is None
    assert match["latest_news_published_at"] is None

    session = SessionLocal()
    company = session.get(Company, "AMD")
    company.latest_news_headline = "AMD posted quarterly results"
    company.latest_news_summary = (
        "AMD posted quarterly results this season. Demand stayed firm."
    )
    company.latest_news_date = "2026-12-11"
    company.latest_news_source = "Wire"
    company.latest_news_url = "ftp://example.com/not-http"
    company.latest_news_unix = None
    session.commit()
    session.close()
    cards = client.get("/cards", params={"user_id": user_id, "limit": 50})
    amd = next(card for card in cards.json()["cards"] if card["ticker"] == "AMD")
    assert amd["news_available"] is True
    assert amd["latest_news_summary"] == (
        "AMD posted quarterly results this season. Demand stayed firm."
    )
    assert amd["latest_news_source"] == "Wire"
    assert amd["latest_news_url"] is None
    assert amd["latest_news_published_at"] is None


def test_discover_like_saves_other_public_and_keeps_it_out_of_curated_decks(client, monkeypatch):
    _block_network(monkeypatch)
    from app.db import SessionLocal, utcnow
    from app.models import Company, CompanyInterest, Like, Match
    from app.services.collections import _active_companies
    from app.services.live import _active_tickers
    from app.services.notifications import evaluate_calm_alerts
    from app.services.ranking import build_ranked_cards
    from app.services.scheduler import stale_tickers

    user_id = _onboard(client, ["gaming", "food_drink"])
    session = SessionLocal()
    try:
        assert session.query(Company).filter(Company.is_curated.is_(False)).count() == 0
        assert session.get(Company, "CELH") is None
    finally:
        session.close()

    swipe = client.post("/like", json={"user_id": user_id, "ticker": "CELH", "source": "swipe"})
    assert swipe.status_code == 404
    assert swipe.json()["detail"] == COMPANY_NOT_FOUND

    saved = client.post(
        "/like",
        json={
            "user_id": user_id,
            "ticker": "celh",
            "source": "discover",
            "current_price": 100.0,
            "price_change_percent": 1.5,
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["matched"] is True
    assert saved.json()["ticker"] == "CELH"

    session = SessionLocal()
    try:
        company = session.get(Company, "CELH")
        assert company is not None
        assert company.is_curated is False
        assert company.status == "active"
        assert company.company_name == "Celsius Holdings, Inc."
        assert company.short_name == "Celsius"
        assert company.logo_url == "https://www.google.com/s2/favicons?domain=celsius.com&sz=128"
        assert company.current_price == 100.0
        assert company.price_change_percent == 1.5
        assert company.latest_quote_at is not None
        assert company.quarterly_summary is None
        assert session.query(CompanyInterest).filter(CompanyInterest.ticker == "CELH").count() == 0
        company.current_price = 110.0
        company.price_change_percent = 2.0
        session.add(
            CompanyInterest(
                ticker="CELH",
                interest="gaming",
                why_line="This line must not put Celsius on the swipe deck.",
            )
        )
        session.commit()
    finally:
        session.close()

    again = client.post(
        "/like",
        json={"user_id": user_id, "ticker": "CELH", "source": "discover"},
    )
    assert again.status_code == 200, again.text

    cards = client.get("/cards", params={"user_id": user_id, "limit": 50})
    assert cards.status_code == 200, cards.text
    assert "CELH" not in {card["ticker"] for card in cards.json()["cards"]}

    session = SessionLocal()
    try:
        company = session.get(Company, "CELH")
        interest = session.query(CompanyInterest).filter(CompanyInterest.ticker == "CELH").one()
        ranked = build_ranked_cards(
            [company],
            {"CELH": [interest]},
            {"CELH": {"gaming"}},
            {"gaming"},
            [],
        )
        assert ranked == []
        active = _active_companies(session, "gaming", set())
        assert "CELH" not in {row.ticker for row in active}
    finally:
        session.close()

    monkeypatch.setattr("app.routers.collections.finnhub_mode_label", lambda: "on")
    collections = client.get("/collections", params={"user_id": user_id})
    assert collections.status_code == 200, collections.text
    tickers = [
        item["ticker"]
        for section in collections.json()["sections"]
        for collection in section["collections"]
        for item in collection["items"]
    ]
    assert "CELH" not in tickers
    assert "CELH" not in _active_tickers()
    assert "NVDA" in _active_tickers()
    session = SessionLocal()
    try:
        company = session.get(Company, "CELH")
        company.latest_quote_at = None
        company.sparkline_updated_at = None
        session.commit()
        price = company.current_price
        percent = company.price_change_percent
    finally:
        session.close()
    from app.services import scheduler

    scheduler._news_refreshed_at.pop("CELH", None)
    quotes, news, sparks = stale_tickers(utcnow())
    assert "CELH" not in quotes + news + sparks
    session = SessionLocal()
    try:
        company = session.get(Company, "CELH")
        company.latest_quote_at = datetime(2026, 12, 11, 15, 0)
        company.current_price = price
        company.price_change_percent = percent
        session.commit()
    finally:
        session.close()

    listed = client.get("/matches", params={"user_id": user_id})
    assert listed.status_code == 200, listed.text
    match = next(item for item in listed.json()["matches"] if item["ticker"] == "CELH")
    assert match["is_curated"] is False
    assert match["liked_price"] == 100.0
    assert match["current_price"] == 110.0
    assert match["price_change_percent"] == 2.0
    assert match["pct_since_liked"] == 10.0
    assert match["logo_url"] == "https://www.google.com/s2/favicons?domain=celsius.com&sz=128"
    assert match["interest"] == "gaming"
    assert match["why_line"] == "Saved from Discover"
    assert match["quarterly_summary"] is None

    session = SessionLocal()
    try:
        session.query(CompanyInterest).filter(CompanyInterest.ticker == "CELH").delete()
        session.commit()
    finally:
        session.close()
    listed = client.get("/matches", params={"user_id": user_id})
    match = next(item for item in listed.json()["matches"] if item["ticker"] == "CELH")
    assert match["interest"] == "Discover"
    assert match["why_line"] == "Saved from Discover"

    updates = client.get("/updates", params={"user_id": user_id})
    assert updates.status_code == 200, updates.text
    body = updates.json()
    assert "alerts" in body and "digest" in body and "updates" in body
    assert body["digest"]["header"]
    assert isinstance(body["alerts"], list)

    from app.models import NotificationPreference

    session = SessionLocal()
    try:
        quiet_hour = (datetime.now(timezone.utc).hour + 6) % 24
        session.add(
            NotificationPreference(
                user_id=user_id,
                expo_push_token="ExponentPushToken[be75]",
                enabled=True,
                quiet_hours_start=f"{quiet_hour:02d}:00",
                quiet_hours_end=f"{quiet_hour:02d}:01",
                timezone="UTC",
                alert_big_moves=True,
                alert_earnings=True,
                alert_sec_filings=True,
                updated_at=utcnow(),
            )
        )
        company = session.get(Company, "CELH")
        company.price_change_percent = 6.5
        company.quarterly_summary = None
        session.commit()
    finally:
        session.close()
    sent = []
    evaluate_calm_alerts(send=lambda token, title, text: sent.append(title))
    assert sent == ["Big move"]

    removed = client.post("/unlike", json={"user_id": user_id, "ticker": "CELH"})
    assert removed.status_code == 200, removed.text
    assert removed.json()["matched"] is False
    listed = client.get("/matches", params={"user_id": user_id})
    assert "CELH" not in {item["ticker"] for item in listed.json()["matches"]}
    session = SessionLocal()
    try:
        assert session.get(Like, (user_id, "CELH")) is None
        assert session.get(Match, (user_id, "CELH")) is None
        assert session.get(Company, "CELH").is_curated is False
    finally:
        session.close()

    cards = client.get("/cards", params={"user_id": user_id, "limit": 50})
    assert "CELH" not in {card["ticker"] for card in cards.json()["cards"]}


def test_discover_like_rejects_private_and_invalid_tickers_and_accepts_hints(client, monkeypatch):
    _block_network(monkeypatch)
    monkeypatch.setenv("FINNHUB_API_KEY", "not-a-real-finnhub-key")
    from app.db import SessionLocal, utcnow
    from app.models import Company, DiscoverFinnhubCache

    user_id = _onboard(client, ["gaming"])

    def _count():
        session = SessionLocal()
        try:
            return session.query(Company).count()
        finally:
            session.close()

    before = _count()
    for payload in (
        {"user_id": user_id, "ticker": "   ", "source": "discover"},
        {"user_id": user_id, "ticker": "TOO LONG", "source": "discover"},
        {"user_id": user_id, "ticker": "bad!!!", "source": "discover"},
    ):
        response = client.post("/like", json=payload)
        assert response.status_code == 400, response.text
        assert response.json()["detail"] == INVALID_TICKER
        assert response.json()["code"] == "bad_request"
        assert "not-a-real-finnhub-key" not in response.text
    assert _count() == before

    private = client.post(
        "/like",
        json={"user_id": user_id, "ticker": "LEGO", "source": "discover", "company_name": "LEGO"},
    )
    assert private.status_code == 400, private.text
    assert private.json()["detail"] == PRIVATE_COMPANY
    named = client.post(
        "/like",
        json={
            "user_id": user_id,
            "ticker": "PRIVX",
            "source": "discover",
            "company_name": "Trader Joe's",
        },
    )
    assert named.status_code == 400, named.text
    assert named.json()["detail"] == PRIVATE_COMPANY
    assert _count() == before
    session = SessionLocal()
    try:
        assert session.get(Company, "LEGO") is None
        assert session.get(Company, "PRIVX") is None
    finally:
        session.close()

    missing = client.post(
        "/like",
        json={"user_id": user_id, "ticker": "ZQZQ", "source": "discover"},
    )
    assert missing.status_code == 404
    assert missing.json()["detail"] == COMPANY_NOT_FOUND
    assert _count() == before

    hinted = client.post(
        "/like",
        json={
            "user_id": user_id,
            "ticker": "zqzq",
            "source": "discover",
            "company_name": "Zeta Public Corp",
            "logo_url": "https://example.com/zeta.png",
            "current_price": 12.5,
            "price_change_percent": -1.25,
            "short_description": "Makes industrial parts.",
        },
    )
    assert hinted.status_code == 200, hinted.text
    swipe = client.post(
        "/like",
        json={
            "user_id": user_id,
            "ticker": "ZZZX",
            "source": "swipe",
            "company_name": "Should Not Be Created",
        },
    )
    assert swipe.status_code == 404
    session = SessionLocal()
    try:
        zeta = session.get(Company, "ZQZQ")
        assert zeta is not None
        assert zeta.is_curated is False
        assert zeta.company_name == "Zeta Public Corp"
        assert zeta.logo_url == "https://example.com/zeta.png"
        assert zeta.current_price == 12.5
        assert zeta.price_change_percent == -1.25
        assert zeta.short_description == "Makes industrial parts."
        assert session.get(Company, "ZZZX") is None
        session.add(
            DiscoverFinnhubCache(
                query_key="ticker:CACH",
                found=True,
                ticker="CACH",
                company_name="Cached Public Inc.",
                exchange="NASDAQ",
                industry="Technology",
                logo_url="https://example.com/cached.png",
                current_price=20.0,
                price_change_percent=2.0,
                quote_fetched_at=utcnow(),
                fetched_at=utcnow(),
            )
        )
        session.commit()
    finally:
        session.close()

    cached = client.post(
        "/like",
        json={"user_id": user_id, "ticker": "CACH", "source": "discover"},
    )
    assert cached.status_code == 200, cached.text
    session = SessionLocal()
    try:
        row = session.get(Company, "CACH")
        assert row is not None
        assert row.is_curated is False
        assert row.company_name == "Cached Public Inc."
        assert row.current_price == 20.0
        assert row.logo_url == "https://example.com/cached.png"
        assert "NASDAQ" in (row.short_description or "")
    finally:
        session.close()
    cards = client.get("/cards", params={"user_id": user_id, "limit": 50})
    assert "ZQZQ" not in {card["ticker"] for card in cards.json()["cards"]}
    assert "CACH" not in {card["ticker"] for card in cards.json()["cards"]}
    matches = client.get("/matches", params={"user_id": user_id}).json()["matches"]
    zeta_match = next(item for item in matches if item["ticker"] == "ZQZQ")
    assert zeta_match["interest"] == "Discover"
    assert zeta_match["why_line"] == "Saved from Discover"
    assert zeta_match["is_curated"] is False
    assert zeta_match["liked_price"] == 12.5

    refused = client.post("/like", json={"user_id": user_id, "ticker": "ZQZQ", "source": "swipe"})
    assert refused.status_code == 400
    assert refused.json()["detail"] == "That company doesn't match the interests you picked."


def test_live_profile_is_used_only_through_the_injected_client(client, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("network call")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    monkeypatch.setenv("FINNHUB_API_KEY", "")

    def fake_get(url, _timeout):
        if "stock/profile2" in url and "symbol=LVCO" in url:
            return 200, {
                "name": "Live Public Corp",
                "ticker": "LVCO",
                "logo": "https://example.com/live.png",
                "exchange": "NYSE",
                "finnhubIndustry": "Media",
            }
        if "stock/profile2" in url and "symbol=RBLL" in url:
            return 200, {"name": "Red Bull", "ticker": "RBLL"}
        if "/quote?" in url:
            return 200, {"c": 15.0, "dp": 1.0}
        raise AssertionError(url)

    monkeypatch.setattr("app.services.discover.finnhub_get_json", fake_get)
    user_id = _onboard(client, ["gaming"])
    saved = client.post(
        "/like",
        json={"user_id": user_id, "ticker": "LVCO", "source": "discover"},
    )
    assert saved.status_code == 200, saved.text
    blocked = client.post(
        "/like",
        json={"user_id": user_id, "ticker": "RBLL", "source": "discover"},
    )
    assert blocked.status_code == 400, blocked.text
    assert blocked.json()["detail"] == PRIVATE_COMPANY

    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    try:
        live = session.get(Company, "LVCO")
        assert live is not None
        assert live.is_curated is False
        assert live.company_name == "Live Public Corp"
        assert live.current_price == 15.0
        assert live.logo_url == "https://example.com/live.png"
        assert session.get(Company, "RBLL") is None
    finally:
        session.close()


def test_existing_sqlite_gains_is_curated_and_postgres_ddl_matches(tmp_path, monkeypatch):
    from app import db as dbmod

    assert dbmod._column_ddl("is_curated", "BOOLEAN", "sqlite") == "BOOLEAN NOT NULL DEFAULT 1"
    assert (
        dbmod._column_ddl("is_curated", "BOOLEAN", "postgresql")
        == "BOOLEAN NOT NULL DEFAULT TRUE"
    )

    db_file = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        """
        CREATE TABLE companies (
            ticker VARCHAR(32) NOT NULL PRIMARY KEY,
            company_name VARCHAR(255) NOT NULL,
            status VARCHAR(16)
        )
        """
    )
    conn.execute(
        "INSERT INTO companies (ticker, company_name, status) VALUES ('NVDA', 'NVIDIA', 'active')"
    )
    conn.commit()
    conn.close()

    previous = (dbmod.ENGINE, dbmod.SessionLocal)
    engine = dbmod.configure_engine("sqlite:///" + db_file.as_posix())
    try:
        dbmod._add_missing_company_columns()
        dbmod._add_missing_company_columns()
        with engine.connect() as check:
            stored = check.exec_driver_sql(
                "SELECT is_curated FROM companies WHERE ticker = 'NVDA'"
            ).scalar()
        assert stored in (1, True)
    finally:
        engine.dispose()
        dbmod.ENGINE, dbmod.SessionLocal = previous

    names = [row[1] for row in sqlite3.connect(db_file).execute("PRAGMA table_info(companies)")]
    assert names.count("is_curated") == 1

    pg = dbmod.make_engine("postgresql://user:placeholder@localhost:5432/fund")
    sqlite_engine = dbmod.make_engine("sqlite:///" + (tmp_path / "mock.db").as_posix())
    try:
        for engine, expected in (
            (pg, "ALTER TABLE companies ADD COLUMN is_curated BOOLEAN NOT NULL DEFAULT TRUE"),
            (sqlite_engine, "ALTER TABLE companies ADD COLUMN is_curated BOOLEAN NOT NULL DEFAULT 1"),
        ):
            executed: list[str] = []

            class Conn:
                def exec_driver_sql(self, sql):
                    executed.append(sql)

            class Begin:
                def __enter__(self):
                    return Conn()

                def __exit__(self, *_args):
                    return False

            class Inspector:
                def has_table(self, name):
                    return name == "companies"

                def get_columns(self, name):
                    present = [name for name, _ddl in dbmod._MISSING_COMPANY_COLUMNS if name != "is_curated"]
                    return [{"name": column} for column in ["ticker", *present]]

            previous = (dbmod.ENGINE, dbmod.SessionLocal)
            dbmod.ENGINE = engine
            monkeypatch.setattr(engine, "begin", lambda: Begin())
            monkeypatch.setattr(dbmod, "inspect", lambda _engine: Inspector())
            try:
                dbmod._add_missing_company_columns()
                assert executed == [expected]
                assert "PRAGMA" not in expected
                assert "placeholder" not in expected
            finally:
                dbmod.ENGINE, dbmod.SessionLocal = previous
    finally:
        pg.dispose()
        sqlite_engine.dispose()
