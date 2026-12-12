"""BE7-1: health, PostgreSQL URLs, dialect-agnostic migrations, opt-in refresh."""

from __future__ import annotations

import threading
from datetime import timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _connect_mapping(engine) -> dict:
    fn = engine.pool._creator
    for cell in fn.__closure__ or ():
        value = cell.cell_contents
        if hasattr(value, "keys") and (
            "check_same_thread" in value or "host" in value or "dbname" in value
        ):
            return dict(value)
    raise AssertionError("connect arguments were not stored on the engine")


def _restore_engine(dbmod, previous):
    dbmod.ENGINE, dbmod.SessionLocal = previous


def test_postgres_urls_normalize_and_keep_sqlite_options_local(tmp_path, monkeypatch):
    from app.db import database_url, make_engine, normalize_database_url

    raw = "postgres://user:placeholder@localhost:5432/fund?sslmode=require"
    normalized = normalize_database_url(raw)
    assert normalized == "postgresql+psycopg://user:placeholder@localhost:5432/fund?sslmode=require"
    assert (
        normalize_database_url("postgresql://user:placeholder@localhost/fund")
        == "postgresql+psycopg://user:placeholder@localhost/fund"
    )
    already = "postgresql+psycopg://user:placeholder@localhost/fund"
    assert normalize_database_url(already) == already
    assert normalize_database_url("sqlite:///fund.db") == "sqlite:///fund.db"

    monkeypatch.setenv("DATABASE_URL", raw)
    assert database_url() == normalized
    monkeypatch.setenv("DATABASE_URL", "   ")
    assert database_url().startswith("sqlite:///")
    assert database_url().endswith("/fund.db")

    pg = make_engine(raw)
    sqlite_engine = make_engine("sqlite:///" + (tmp_path / "local.db").as_posix())
    try:
        assert pg.dialect.name == "postgresql"
        assert pg.url.drivername == "postgresql+psycopg"
        assert "sslmode=require" in str(pg.url)
        assert pg.pool._pre_ping is True
        assert "check_same_thread" not in _connect_mapping(pg)
        assert sqlite_engine.pool._pre_ping is False
        assert _connect_mapping(sqlite_engine)["check_same_thread"] is False
        assert _connect_mapping(sqlite_engine)["timeout"] == 30
    finally:
        pg.dispose()
        sqlite_engine.dispose()


def test_startup_migration_uses_inspect_on_sqlite_and_is_idempotent(tmp_path):
    import sqlite3

    from sqlalchemy import inspect as sa_inspect

    from app import db as dbmod

    db_file = tmp_path / "old.db"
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
        """
        CREATE TABLE likes (
            user_id VARCHAR(64) NOT NULL,
            ticker VARCHAR(32) NOT NULL,
            created_at DATETIME,
            PRIMARY KEY (user_id, ticker)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE sec_filings (
            accession VARCHAR(32) PRIMARY KEY,
            ticker VARCHAR(32) NOT NULL,
            cik VARCHAR(10) NOT NULL,
            form VARCHAR(16) NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()

    previous = (dbmod.ENGINE, dbmod.SessionLocal)
    engine = dbmod.configure_engine("sqlite:///" + db_file.resolve().as_posix())
    try:
        dbmod._add_missing_company_columns()
        dbmod._add_missing_like_columns()
        dbmod._add_missing_sec_filing_columns()
        inspector = sa_inspect(engine)
        company_cols = {column["name"] for column in inspector.get_columns("companies")}
        assert {"short_name", "sparkline_json", "latest_quote_at", "how_they_make_money"} <= company_cols
        like_cols = {column["name"] for column in inspector.get_columns("likes")}
        assert "liked_price" in like_cols
        filing_cols = {column["name"] for column in inspector.get_columns("sec_filings")}
        assert {"measure", "hide_reason", "text_outcome"} <= filing_cols
        dbmod._add_missing_company_columns()
        dbmod._add_missing_like_columns()
        dbmod._add_missing_sec_filing_columns()
    finally:
        engine.dispose()
        _restore_engine(dbmod, previous)

    check = sqlite3.connect(db_file)
    try:
        names = [row[1] for row in check.execute("PRAGMA table_info(companies)")]
    finally:
        check.close()
    assert names.count("short_name") == 1
    assert names.count("latest_quote_at") == 1


def test_postgres_migration_plans_timestamp_columns_without_pragma(monkeypatch):
    from app import db as dbmod

    pg = dbmod.make_engine("postgresql://user:placeholder@localhost:5432/fund")
    executed: list[str] = []
    seen: list[str] = []

    class Conn:
        def exec_driver_sql(self, sql):
            executed.append(sql)

    class Begin:
        def __enter__(self):
            return Conn()

        def __exit__(self, *_args):
            return False

    class Inspector:
        def __init__(self, columns):
            self._columns = columns

        def has_table(self, name):
            return name == "companies"

        def get_columns(self, name):
            seen.append(name)
            return [{"name": column} for column in self._columns]

    inspector = Inspector(["ticker"])
    previous = (dbmod.ENGINE, dbmod.SessionLocal)
    dbmod.ENGINE = pg
    monkeypatch.setattr(pg, "begin", lambda: Begin())
    monkeypatch.setattr(dbmod, "inspect", lambda _engine: inspector)
    try:
        dbmod._add_missing_company_columns()
        assert seen == ["companies"]
        assert executed
        assert all("PRAGMA" not in sql for sql in executed)
        assert any(sql == "ALTER TABLE companies ADD COLUMN short_name TEXT" for sql in executed)
        assert any(
            sql == "ALTER TABLE companies ADD COLUMN latest_quote_at TIMESTAMP" for sql in executed
        )
        assert all("placeholder" not in sql for sql in executed)
        executed.clear()
        present = ["ticker"] + [name for name, _ddl in dbmod._MISSING_COMPANY_COLUMNS]
        inspector._columns = present
        dbmod._add_missing_company_columns()
        assert executed == []
        assert dbmod._ddl_type("DATETIME", "postgresql") == "TIMESTAMP"
        assert dbmod._ddl_type("DATETIME", "sqlite") == "DATETIME"
        assert dbmod._ddl_type("TEXT", "postgresql") == "TEXT"
    finally:
        pg.dispose()
        _restore_engine(dbmod, previous)


def test_init_db_creates_notification_tables_twice(tmp_path):
    from sqlalchemy import inspect as sa_inspect

    from app import db as dbmod

    previous = (dbmod.ENGINE, dbmod.SessionLocal)
    engine = dbmod.configure_engine("sqlite:///" + (tmp_path / "fresh.db").as_posix())
    try:
        dbmod.init_db()
        dbmod.init_db()
        inspector = sa_inspect(engine)
        tables = set(inspector.get_table_names())
        assert "notification_preferences" in tables
        assert "notification_deliveries" in tables
        prefs = {column["name"] for column in inspector.get_columns("notification_preferences")}
        assert {
            "user_id",
            "expo_push_token",
            "enabled",
            "quiet_hours_start",
            "quiet_hours_end",
            "timezone",
            "alert_big_moves",
            "alert_earnings",
            "alert_sec_filings",
            "updated_at",
        } <= prefs
        deliveries = {column["name"] for column in inspector.get_columns("notification_deliveries")}
        assert {"event_key", "event_type", "sent_at", "title", "body"} <= deliveries
    finally:
        engine.dispose()
        _restore_engine(dbmod, previous)


def test_render_blueprint_wires_postgres_without_secrets():
    text = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "name: fund-db" in text
    assert "name: fund-api" in text
    assert "rootDir: backend" in text
    assert "buildCommand: pip install -r requirements.txt" in text
    assert "startCommand: uvicorn app.main:app --host 0.0.0.0 --port $PORT" in text
    assert "healthCheckPath: /health" in text
    assert "property: connectionString" in text
    assert "key: FINNHUB_API_KEY" in text
    assert "key: CORS_ORIGINS" in text
    assert "sync: false" in text
    assert 'key: FUND_BACKGROUND_REFRESH' in text
    assert 'value: "1"' in text
    assert "postgres://" not in text
    assert "postgresql://" not in text
    assert "sk-" not in text
    assert "API_KEY:" not in text


def test_health_reports_sqlite_seed_and_stays_quiet(client, monkeypatch):
    from app.db import SessionLocal
    from app.models import Company

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:dbsecret@db.internal:5432/fund")
    monkeypatch.setenv("FUND_BACKGROUND_REFRESH", "1")
    monkeypatch.setenv("FINNHUB_API_KEY", "")
    off = client.get("/health")
    assert off.status_code == 200
    assert off.json()["finnhub_configured"] is False
    assert off.json()["finnhub"] == "off"

    monkeypatch.setenv("FINNHUB_API_KEY", "not-a-real-finnhub-key")
    response = client.get("/health")
    assert response.status_code == 200
    session = SessionLocal()
    count = session.query(Company).count()
    session.close()
    assert count > 0
    assert response.json() == {
        "status": "ok",
        "database": "ok",
        "db_backend": "sqlite",
        "companies_seeded": count,
        "finnhub_configured": True,
        "finnhub": "on",
        "background_refresh_enabled": False,
    }
    blob = off.text + response.text
    for secret in ("not-a-real-finnhub-key", "dbsecret", "postgresql://", "db.internal"):
        assert secret not in blob
    names = [thread.name for thread in threading.enumerate()]
    assert "fund-background-refresh" not in names


def test_health_is_503_when_the_database_cannot_be_reached(client, monkeypatch):
    from app import db as dbmod

    def broken(*_args, **_kwargs):
        raise RuntimeError("postgresql://user:dbsecret@db.internal:5432/fund")

    monkeypatch.setattr(dbmod.ENGINE, "connect", broken)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {
        "detail": "This information isn't available yet. Check back a little later.",
        "code": "data_unavailable",
    }
    for secret in ("dbsecret", "postgresql://", "db.internal", "Traceback"):
        assert secret not in response.text


def test_scheduler_is_off_unless_explicitly_enabled(monkeypatch):
    from app.services import scheduler

    monkeypatch.setattr(scheduler, "_running_under_pytest", lambda: False)
    monkeypatch.delenv("FUND_OFFLINE", raising=False)
    monkeypatch.delenv("FUND_BACKGROUND_REFRESH", raising=False)
    assert scheduler.background_refresh_enabled() is False
    assert scheduler.start_scheduler() is False

    monkeypatch.setenv("FUND_BACKGROUND_REFRESH", "true")
    assert scheduler.background_refresh_enabled() is False

    monkeypatch.setenv("FUND_BACKGROUND_REFRESH", "1")
    monkeypatch.setenv("FUND_OFFLINE", "1")
    assert scheduler.background_refresh_enabled() is False
    monkeypatch.setenv("FUND_OFFLINE", "true")
    assert scheduler.background_refresh_enabled() is False


def test_pytest_keeps_the_scheduler_off_even_when_the_flag_is_on(monkeypatch):
    from app.services import scheduler

    monkeypatch.delenv("FUND_OFFLINE", raising=False)
    monkeypatch.setenv("FUND_BACKGROUND_REFRESH", "1")
    assert scheduler.background_refresh_enabled() is False
    assert scheduler.start_scheduler() is False


def _enable_scheduler(monkeypatch):
    from app.services import scheduler

    monkeypatch.setattr(scheduler, "_running_under_pytest", lambda: False)
    monkeypatch.delenv("FUND_OFFLINE", raising=False)
    monkeypatch.setenv("FUND_BACKGROUND_REFRESH", "1")
    return scheduler


def test_scheduler_starts_once_and_stops_cleanly(monkeypatch):
    scheduler = _enable_scheduler(monkeypatch)
    started = threading.Event()

    def cycle(stop_event):
        started.set()
        stop_event.wait(2)

    monkeypatch.setattr(scheduler, "run_refresh_cycle", cycle)
    try:
        assert scheduler.start_scheduler(interval_seconds=0.01) is True
        assert started.wait(2)
        thread = scheduler._thread
        assert thread is not None
        assert thread.daemon is True
        assert thread.name == "fund-background-refresh"
        assert scheduler.start_scheduler(interval_seconds=0.01) is False
        scheduler.stop_scheduler()
        assert thread.is_alive() is False
    finally:
        scheduler.stop_scheduler()


def test_scheduler_keeps_running_after_a_failed_cycle(monkeypatch):
    scheduler = _enable_scheduler(monkeypatch)
    calls: list[int] = []

    def cycle(stop_event):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        stop_event.set()

    monkeypatch.setattr(scheduler, "run_refresh_cycle", cycle)
    try:
        assert scheduler.start_scheduler(interval_seconds=0.01) is True
        thread = scheduler._thread
        assert thread is not None
        thread.join(timeout=2)
        assert len(calls) >= 2
        assert thread.is_alive() is False
    finally:
        scheduler.stop_scheduler()


def test_refresh_cycle_evaluates_alerts_and_skips_them_when_stopped(monkeypatch):
    from app.services import scheduler

    order: list[str] = []

    def refresh(_stop=None):
        order.append("refresh")
        raise RuntimeError("boom")

    def evaluate():
        order.append("evaluate")
        return 0

    monkeypatch.setattr(scheduler, "refresh_stale_catalog", refresh)
    monkeypatch.setattr("app.services.notifications.evaluate_calm_alerts", evaluate)
    scheduler.run_refresh_cycle(threading.Event())
    assert order == ["refresh", "evaluate"]

    order.clear()

    def stop_during_refresh(stop_event):
        order.append("refresh")
        stop_event.set()

    monkeypatch.setattr(scheduler, "refresh_stale_catalog", stop_during_refresh)
    scheduler.run_refresh_cycle(threading.Event())
    assert order == ["refresh"]


def test_offline_refresh_does_not_call_finnhub_or_the_network(client, monkeypatch):
    from app.services import scheduler

    def boom(*_args, **_kwargs):
        raise AssertionError("network or finnhub refresh")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    monkeypatch.setattr("app.services.live._refresh_phase", boom)
    scheduler._news_refreshed_at.clear()
    scheduler.refresh_stale_catalog(None)
    scheduler.run_refresh_cycle(threading.Event())


def test_stale_selection_is_limited_to_active_companies(client):
    from app.db import SessionLocal, utcnow
    from app.models import Company
    from app.services import scheduler

    now = utcnow()
    scheduler._news_refreshed_at.clear()
    session = SessionLocal()
    try:
        for company in session.query(Company).all():
            company.latest_quote_at = now
            company.sparkline_updated_at = now
            scheduler._news_refreshed_at[company.ticker] = now
        nvda = session.get(Company, "NVDA")
        amd = session.get(Company, "AMD")
        msft = session.get(Company, "MSFT")
        sony = session.get(Company, "SONY")
        assert nvda is not None and amd is not None and msft is not None and sony is not None
        nvda.latest_quote_at = now - timedelta(minutes=10)
        amd.sparkline_updated_at = now - timedelta(hours=12)
        scheduler._news_refreshed_at.pop("MSFT", None)
        sony.status = "delisted"
        sony.latest_quote_at = None
        sony.sparkline_updated_at = None
        session.commit()
    finally:
        session.close()

    quotes, news, sparks = scheduler.stale_tickers(now)
    assert quotes == ["NVDA"]
    assert news == ["MSFT"]
    assert sparks == ["AMD"]
    assert "SONY" not in quotes + news + sparks


def _prime_market_rows(stale_quotes: set[str]) -> None:
    from app.db import SessionLocal, utcnow
    from app.models import Company
    from app.services import scheduler

    now = utcnow()
    session = SessionLocal()
    try:
        for company in session.query(Company).all():
            company.sparkline_updated_at = now
            scheduler._news_refreshed_at[company.ticker] = now
            if company.ticker in stale_quotes:
                company.latest_quote_at = now - timedelta(minutes=11)
            else:
                company.latest_quote_at = now
        session.commit()
    finally:
        session.close()


def test_stale_quote_refresh_uses_the_shared_finnhub_throttle(client, monkeypatch, tmp_path):
    from app.services import scheduler
    from app.services.finnhub import FinnhubClient

    _prime_market_rows({"NVDA"})
    monkeypatch.setenv("FINNHUB_API_KEY", "placeholder-not-a-key")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "1")
    monkeypatch.setattr("app.services.live.DEFAULT_CACHE_DIR", tmp_path / "finnhub-cache")
    monkeypatch.setattr("app.services.live._client", None)
    paced: list[float | None] = []
    requested: list[tuple[str, dict]] = []

    def pace(min_interval_sec=None):
        paced.append(min_interval_sec)

    def fake_request(self, endpoint, params, cache_path, ttl, max_retries=4):
        self._throttle()
        requested.append((endpoint, dict(params)))
        if endpoint == "quote":
            return {"c": 10.0, "d": 0.5, "dp": 1.0, "t": 1760000000}
        return []

    def boom(*_args, **_kwargs):
        raise AssertionError("network call")

    monkeypatch.setattr("app.services.finnhub.pace_finnhub", pace)
    monkeypatch.setattr(FinnhubClient, "_request_with_retry", fake_request)
    monkeypatch.setattr("urllib.request.urlopen", boom)
    scheduler.refresh_stale_catalog(None)
    assert paced == [1.1]
    assert requested == [("quote", {"symbol": "NVDA"})]


def test_quote_refresh_isolates_errors_and_honors_stop(client, monkeypatch):
    from app.services import scheduler

    _prime_market_rows({"AMD", "NVDA"})
    monkeypatch.setenv("FINNHUB_API_KEY", "placeholder-not-a-key")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "1")
    seen: list[str] = []

    def phase(ticker, kind):
        seen.append(f"{kind}:{ticker}")
        if ticker == "AMD":
            raise RuntimeError("boom")

    monkeypatch.setattr("app.services.live._refresh_phase", phase)
    scheduler.refresh_stale_catalog(None)
    assert seen == ["quote:AMD", "quote:NVDA"]

    seen.clear()
    stop = threading.Event()

    def stop_after_first(ticker, kind):
        seen.append(f"{kind}:{ticker}")
        stop.set()

    monkeypatch.setattr("app.services.live._refresh_phase", stop_after_first)
    scheduler.refresh_stale_catalog(stop)
    assert seen == ["quote:AMD"]
