"""Database setup.

SQLite is the local default. Set DATABASE_URL to a postgres:// or
postgresql:// URL for PostgreSQL. Those URLs are rewritten to
postgresql+psycopg:// so SQLAlchemy 2 can open them.
"""

from __future__ import annotations

import os
import re
import sqlite3
import time
from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SQLITE_PATH = BACKEND_DIR / "fund.db"

# sqlite3.connect timeout is in seconds. PRAGMA busy_timeout is milliseconds.
SQLITE_CONNECT_TIMEOUT_SECONDS = 30
SQLITE_BUSY_TIMEOUT_MS = 30000
# journal_mode=WAL on a brand-new file can raise "database is locked" immediately
# (SQLITE_LOCKED, which busy_timeout does not wait out). Retry those, then move on.
_WAL_RETRY_DELAYS_SECONDS = (0.02, 0.05, 0.1, 0.2)

ENGINE = None
SessionLocal = None


def utcnow() -> datetime:
    """Naive UTC timestamp. Portable across SQLite and PostgreSQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


def normalize_database_url(url: str) -> str:
    """Rewrite postgres URLs to the SQLAlchemy 2 psycopg driver.

    postgresql:// is checked before postgres://. The longer scheme starts
    with the shorter one, so the other order would rewrite it twice.
    """
    stripped = url.strip()
    if stripped.startswith("postgresql+psycopg://"):
        return stripped
    if stripped.startswith("postgresql://"):
        return "postgresql+psycopg://" + stripped[len("postgresql://") :]
    if stripped.startswith("postgres://"):
        return "postgresql+psycopg://" + stripped[len("postgres://") :]
    return stripped


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        return normalize_database_url(url)
    return "sqlite:///" + DEFAULT_SQLITE_PATH.as_posix()


def make_engine(url: str):
    """Create an engine. Two SQLite engines may open the same file."""
    url = normalize_database_url(url)
    engine_kwargs: dict = {"future": True}
    if url.startswith("sqlite"):
        # The background Finnhub thread and request handlers share this file.
        # check_same_thread and the WAL pragma are SQLite-only.
        engine_kwargs["connect_args"] = {
            "check_same_thread": False,
            "timeout": SQLITE_CONNECT_TIMEOUT_SECONDS,
        }
    elif url.startswith("postgresql"):
        engine_kwargs["pool_pre_ping"] = True
    engine = create_engine(url, **engine_kwargs)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(conn, _record):  # noqa: ANN001
            cursor = conn.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
                _enable_wal(cursor)
            finally:
                cursor.close()

    return engine


def _enable_wal(cursor) -> None:
    """Set WAL. Skip it if the file stays locked, instead of crashing startup."""
    attempts = len(_WAL_RETRY_DELAYS_SECONDS) + 1
    for attempt in range(attempts):
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower():
                raise
            if attempt == attempts - 1:
                return
            time.sleep(_WAL_RETRY_DELAYS_SECONDS[attempt])


def configure_engine(url: str | None = None):
    """Create the engine. Safe to call again (tests use a fresh database)."""
    global ENGINE, SessionLocal
    url = url or database_url()
    ENGINE = make_engine(url)
    SessionLocal = sessionmaker(bind=ENGINE, autoflush=False, autocommit=False, future=True)
    return ENGINE


def init_db() -> None:
    """Create missing tables and additive columns.

    `barcode_cache` and `discover_finnhub_cache` are added by `create_all`
    on a fresh file and on a database that already has users, swipes,
    matches, alerts, and cached companies. Existing rows are left alone.

    Account columns on `users`, plus `user_sessions`, `friendships`, and
    `direct_messages`, are added the same way. An older users table gains
    nullable handle, display name, and password hash columns, and
    share_activity defaulting to false. Existing rows are not rewritten.
    `company_interest_pills` is a new table, so `create_all` adds it on
    SQLite and PostgreSQL without altering companies. A second startup
    finds the table and leaves its rows alone.
    """
    # Import models so they register on Base before create_all.
    from app import models  # noqa: F401

    if ENGINE is None:
        configure_engine()
    Base.metadata.create_all(ENGINE)
    _add_missing_company_columns()
    _add_missing_sec_filing_columns()
    _add_missing_like_columns()
    _add_missing_user_columns()
    _ensure_users_handle_unique_index()


# Columns added after the first release. create_all does not alter an existing table.
_MISSING_COMPANY_COLUMNS = (
    ("short_name", "TEXT"),
    ("sub_theme", "VARCHAR(64)"),
    ("latest_quote_at", "DATETIME"),
    ("latest_news_source", "TEXT"),
    ("latest_news_url", "TEXT"),
    ("latest_news_id", "TEXT"),
    ("latest_news_unix", "FLOAT"),
    ("how_they_make_money", "TEXT"),
    ("bull_case", "TEXT"),
    ("bear_case", "TEXT"),
    ("sparkline_json", "TEXT"),
    ("sparkline_updated_at", "DATETIME"),
    # Existing rows are curated. Discover-liked stocks set this false themselves.
    ("is_curated", "BOOLEAN"),
)


def _add_missing_company_columns() -> None:
    """Add company columns on a database created before them.

    Do not drop or recreate the table. Rows already in the file stay.
    """
    _add_missing_columns("companies", _MISSING_COMPANY_COLUMNS)


# Columns added for filing-text confirmation. create_all does not alter an existing table.
_MISSING_SEC_FILING_COLUMNS = (
    ("measure", "TEXT"),
    ("figure", "TEXT"),
    ("exhibit_url", "TEXT"),
    ("is_quarter", "BOOLEAN"),
    ("counterparty", "TEXT"),
    ("side", "VARCHAR(16)"),
    ("stage", "VARCHAR(16)"),
    ("asset", "TEXT"),
    ("person", "TEXT"),
    ("role", "TEXT"),
    ("lead_direction", "VARCHAR(16)"),
    ("resigned_or_retired", "BOOLEAN"),
    ("eff_date", "VARCHAR(32)"),
    ("guide_direction", "VARCHAR(16)"),
    ("period_label", "TEXT"),
    ("leaders_json", "TEXT"),
    ("text_outcome", "VARCHAR(24)"),
    ("hide_reason", "VARCHAR(32)"),
)


def _add_missing_sec_filing_columns() -> None:
    """Add filing columns on a database created before text confirmation."""
    _add_missing_columns("sec_filings", _MISSING_SEC_FILING_COLUMNS)


# Columns added for the like-price snapshot. create_all does not alter an existing table.
_MISSING_LIKE_COLUMNS = (
    ("liked_price", "FLOAT"),
)


def _add_missing_like_columns() -> None:
    """Add like columns on a database created before them.

    Do not drop or recreate the table. Rows already in the file stay, and
    liked_price stays NULL until a new like snapshots a cached price.
    """
    _add_missing_columns("likes", _MISSING_LIKE_COLUMNS)


# Columns added for claimed accounts. create_all does not alter an existing users table.
# share_activity defaults off so anonymous rows stay private.
_MISSING_USER_COLUMNS = (
    ("handle", "TEXT"),
    ("display_name", "TEXT"),
    ("password_hash", "TEXT"),
    ("share_activity", "BOOLEAN"),
)


def _add_missing_user_columns() -> None:
    """Add account columns on a users table created before handles existed.

    Existing rows keep their id. handle and password_hash stay NULL, and
    share_activity is filled with false, so anonymous users keep working.
    """
    _add_missing_columns("users", _MISSING_USER_COLUMNS)


def _handle_already_unique(inspector) -> bool:
    """True when handle already has a unique index or a unique constraint."""
    try:
        indexes = inspector.get_indexes("users")
    except Exception:
        indexes = []
    for index in indexes:
        if index.get("unique") and (index.get("column_names") or []) == ["handle"]:
            return True
    try:
        constraints = inspector.get_unique_constraints("users")
    except Exception:
        constraints = []
    for constraint in constraints:
        if (constraint.get("column_names") or []) == ["handle"]:
            return True
    return False


def _ensure_users_handle_unique_index() -> None:
    """Unique index on handle. Multiple NULL handles stay allowed.

    A database created by create_all already has the unique constraint.
    A database upgraded from an older users table needs the index added.
    The same SQL runs on SQLite and PostgreSQL.
    """
    if ENGINE is None:
        return
    inspector = inspect(ENGINE)
    if not inspector.has_table("users"):
        return
    present = {column["name"] for column in inspector.get_columns("users")}
    if "handle" not in present:
        return
    if _handle_already_unique(inspector):
        return
    try:
        with ENGINE.begin() as conn:
            conn.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_handle ON users (handle)"
            )
    except Exception as exc:
        message = str(exc).lower()
        if "already exists" in message or "duplicate" in message:
            return
        raise


_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DDL_TYPES = frozenset(
    {
        "TEXT",
        "FLOAT",
        "BOOLEAN",
        "DATETIME",
        "TIMESTAMP",
        "VARCHAR(16)",
        "VARCHAR(24)",
        "VARCHAR(32)",
        "VARCHAR(64)",
    }
)


def _ddl_type(column_type: str, dialect_name: str) -> str:
    """Portable column type. PostgreSQL has TIMESTAMP, not DATETIME."""
    if dialect_name == "postgresql" and column_type == "DATETIME":
        return "TIMESTAMP"
    return column_type


def _column_ddl(name: str, column_type: str, dialect_name: str) -> str:
    """DDL fragment for one added column.

    `is_curated` is NOT NULL with a default so an existing companies table
    fills every current row as curated. SQLite stores 1. PostgreSQL stores TRUE.
    """
    if name == "is_curated":
        if column_type != "BOOLEAN":
            raise RuntimeError("invalid column type")
        literal = "TRUE" if dialect_name == "postgresql" else "1"
        return f"BOOLEAN NOT NULL DEFAULT {literal}"
    # Opt-in. SQLite stores 0. PostgreSQL stores FALSE. Existing users stay private.
    if name == "share_activity":
        if column_type != "BOOLEAN":
            raise RuntimeError("invalid column type")
        literal = "FALSE" if dialect_name == "postgresql" else "0"
        return f"BOOLEAN NOT NULL DEFAULT {literal}"
    ddl = _ddl_type(column_type, dialect_name)
    if ddl not in _DDL_TYPES:
        raise RuntimeError("invalid column type")
    return ddl


def _add_missing_columns(table_name: str, columns: tuple[tuple[str, str], ...]) -> None:
    """Add columns that inspect() does not already see.

    Uses SQLAlchemy's inspector so the same startup path works on SQLite
    and PostgreSQL. A second run finds the new columns and does nothing.
    """
    if ENGINE is None:
        return
    if _IDENT.fullmatch(table_name) is None:
        raise RuntimeError("invalid table name")
    inspector = inspect(ENGINE)
    if not inspector.has_table(table_name):
        return
    present = {column["name"] for column in inspector.get_columns(table_name)}
    dialect_name = ENGINE.dialect.name
    pending: list[tuple[str, str]] = []
    for name, column_type in columns:
        if name in present:
            continue
        if _IDENT.fullmatch(name) is None:
            raise RuntimeError("invalid column name")
        pending.append((name, _column_ddl(name, column_type, dialect_name)))
    if not pending:
        return
    # One transaction per column. A duplicate-column error on PostgreSQL
    # aborts that transaction, and the next column still gets its own.
    for name, ddl in pending:
        try:
            with ENGINE.begin() as conn:
                conn.exec_driver_sql(f"ALTER TABLE {table_name} ADD COLUMN {name} {ddl}")
        except Exception as exc:
            message = str(exc).lower()
            if "duplicate column" in message or "already exists" in message:
                continue
            raise


def get_db() -> Generator[Session, None, None]:
    if SessionLocal is None:
        configure_engine()
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
