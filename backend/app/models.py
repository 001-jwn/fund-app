"""SQLite tables for Milestone 1. Column types are portable to PostgreSQL."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, utcnow


class Company(Base):
    __tablename__ = "companies"

    ticker: Mapped[str] = mapped_column(String(32), primary_key=True)
    company_name: Mapped[str] = mapped_column(String(255))
    # Nullable. Older fund.db files gain this column at startup; blank falls back to company_name.
    short_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Nullable. Older fund.db files gain this column at startup. Blank means no sub-theme.
    sub_theme: Mapped[str | None] = mapped_column(String(64), nullable=True)
    short_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    price_change_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Nullable on purpose. Milestone 1 never fills or displays this.
    holder_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latest_news_headline: Mapped[str | None] = mapped_column(Text, nullable=True)
    latest_news_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    latest_news_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Quote time and the picked article's source and URL. Nullable so older
    # fund.db files can gain the columns without a rebuild.
    latest_quote_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    latest_news_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    latest_news_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Article id and source time for the news24h alert gate. Not shown on cards.
    latest_news_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    latest_news_unix: Mapped[float | None] = mapped_column(Float, nullable=True)
    quarterly_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_quarter_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    logo_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active")
    data_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Curated card copy. Nullable so a database from before Milestone 5
    # can gain the columns without a rebuild.
    how_they_make_money: Mapped[str | None] = mapped_column(Text, nullable=True)
    bull_case: Mapped[str | None] = mapped_column(Text, nullable=True)
    bear_case: Mapped[str | None] = mapped_column(Text, nullable=True)
    # JSON array of daily closes, oldest first. The refresher fills it.
    sparkline_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    sparkline_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Seeded companies are curated. A Discover like of an other_public stock
    # stores False so it can be matched without entering the swipe deck.
    # Older databases gain the column at startup, defaulting existing rows to curated.
    is_curated: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("TRUE"),
    )


class CompanyInterest(Base):
    __tablename__ = "company_interests"

    ticker: Mapped[str] = mapped_column(ForeignKey("companies.ticker"), primary_key=True)
    interest: Mapped[str] = mapped_column(String(32), primary_key=True)
    why_line: Mapped[str] = mapped_column(Text)


class CompanyInterestPill(Base):
    """Multi-tag pills for one curated company. Slugs fit String(32)."""

    __tablename__ = "company_interest_pills"

    ticker: Mapped[str] = mapped_column(ForeignKey("companies.ticker"), primary_key=True)
    pill: Mapped[str] = mapped_column(String(32), primary_key=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # Nullable so anonymous onboarding users stay valid. A claimed account
    # stores a lowercase handle. Older fund.db files gain these columns at startup.
    handle: Mapped[str | None] = mapped_column(Text, nullable=True, unique=True)
    display_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    # scrypt (or pbkdf2) hash. Never a plaintext password.
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Opt-in. Existing rows and new anonymous users stay private.
    share_activity: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("FALSE"),
    )


class UserInterest(Base):
    __tablename__ = "user_interests"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    interest: Mapped[str] = mapped_column(String(32), primary_key=True)


class Like(Base):
    __tablename__ = "likes"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("companies.ticker"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # Nullable. Older fund.db files gain this column at startup. NULL means the
    # like was saved before a price was snapshotted, or the cached price was
    # missing or not a positive finite number.
    liked_price: Mapped[float | None] = mapped_column(Float, nullable=True)


class Dislike(Base):
    __tablename__ = "dislikes"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("companies.ticker"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Match(Base):
    __tablename__ = "matches"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("companies.ticker"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EarningsCalendar(Base):
    """One cached calendar/earnings row per ticker. Missing row means not warmed."""

    __tablename__ = "earnings_calendar"

    ticker: Mapped[str] = mapped_column(ForeignKey("companies.ticker"), primary_key=True)
    report_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    hour: Mapped[str | None] = mapped_column(String(16), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (UniqueConstraint("user_id", "ticker", "kind", "dedupe_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    ticker: Mapped[str] = mapped_column(ForeignKey("companies.ticker"))
    kind: Mapped[str] = mapped_column(String(16))
    dedupe_key: Mapped[str] = mapped_column(Text)
    facts: Mapped[str] = mapped_column(Text)
    line: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    seen: Mapped[bool] = mapped_column(Boolean, default=False)


class SecFiling(Base):
    """One EDGAR filing. The accession number is the primary key."""

    __tablename__ = "sec_filings"

    accession: Mapped[str] = mapped_column(String(32), primary_key=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("companies.ticker"))
    cik: Mapped[str] = mapped_column(String(10))
    form: Mapped[str] = mapped_column(String(16))
    filed_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    accepted_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    items: Mapped[str | None] = mapped_column(Text, nullable=True)
    h3_candidate: Mapped[bool] = mapped_column(Boolean, default=False)
    h3_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    filing_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    report_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_plain: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    amends_accession: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Filled only after the filing text is read. Older databases gain these
    # columns at startup. Empty means the filing is not confirmed.
    measure: Mapped[str | None] = mapped_column(Text, nullable=True)
    figure: Mapped[str | None] = mapped_column(Text, nullable=True)
    exhibit_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_quarter: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    counterparty: Mapped[str | None] = mapped_column(Text, nullable=True)
    side: Mapped[str | None] = mapped_column(String(16), nullable=True)
    stage: Mapped[str | None] = mapped_column(String(16), nullable=True)
    asset: Mapped[str | None] = mapped_column(Text, nullable=True)
    person: Mapped[str | None] = mapped_column(Text, nullable=True)
    role: Mapped[str | None] = mapped_column(Text, nullable=True)
    lead_direction: Mapped[str | None] = mapped_column(String(16), nullable=True)
    resigned_or_retired: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    eff_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    guide_direction: Mapped[str | None] = mapped_column(String(16), nullable=True)
    period_label: Mapped[str | None] = mapped_column(Text, nullable=True)
    leaders_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    text_outcome: Mapped[str | None] = mapped_column(String(24), nullable=True)
    # Internal only. Never copied into an API response or a K3 line.
    hide_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)


class SecFetchState(Base):
    """TTL timestamps and a short-lived backoff. No secrets."""

    __tablename__ = "sec_fetch_state"

    state_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    backoff_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    note: Mapped[str | None] = mapped_column(String(80), nullable=True)


class AlertBaseline(Base):
    __tablename__ = "alert_baselines"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("companies.ticker"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    baseline_key: Mapped[str] = mapped_column(Text)
    set_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BarcodeCache(Base):
    """One normalized UPC/EAN lookup.

    `create_all` adds this table on a new or existing SQLite file. Older rows
    in other tables are left alone.
    """

    __tablename__ = "barcode_cache"

    barcode: Mapped[str] = mapped_column(String(14), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    product_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    brands: Mapped[str | None] = mapped_column(Text, nullable=True)
    brand_owner: Mapped[str | None] = mapped_column(Text, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DiscoverFinnhubCache(Base):
    """One cached Finnhub discover lookup, keyed by normalized query.

    `create_all` adds this table on a new or existing database. A hit keeps
    search and profile fields for 7 days and quote fields for 10 minutes.
    A confirmed miss keeps `found` false for 24 hours. Upstream errors are
    not written here.
    """

    __tablename__ = "discover_finnhub_cache"

    query_key: Mapped[str] = mapped_column(Text, primary_key=True)
    found: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ticker: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    company_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    exchange: Mapped[str | None] = mapped_column(Text, nullable=True)
    industry: Mapped[str | None] = mapped_column(Text, nullable=True)
    logo_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    price_change_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    quote_fetched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class NotificationPreference(Base):
    """Per-user calm push settings. Missing row means the defaults."""

    __tablename__ = "notification_preferences"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    expo_push_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    quiet_hours_start: Mapped[str] = mapped_column(String(5), default="22:00", nullable=False)
    quiet_hours_end: Mapped[str] = mapped_column(String(5), default="08:00", nullable=False)
    timezone: Mapped[str] = mapped_column(String(80), default="America/New_York", nullable=False)
    alert_big_moves: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    alert_earnings: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    alert_sec_filings: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class NotificationDelivery(Base):
    """One sent push. event_key is unique per user so the same event is not sent twice."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (UniqueConstraint("user_id", "event_key", name="uq_notification_delivery_user_event"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    ticker: Mapped[str] = mapped_column(String(32))
    event_type: Mapped[str] = mapped_column(String(16))
    event_key: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class UserSession(Base):
    """One login. The raw token is never stored, only its SHA-256 hash."""

    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Friendship(Base):
    """One pair request. The reverse pair is rejected in the application."""

    __tablename__ = "friendships"
    __table_args__ = (
        UniqueConstraint("requester_id", "addressee_id", name="uq_friendships_requester_addressee"),
        CheckConstraint("status IN ('pending', 'accepted')", name="ck_friendships_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    requester_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    addressee_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DirectMessage(Base):
    """A direct message. body and ticker may each be empty, but not both."""

    __tablename__ = "direct_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sender_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    recipient_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    ticker: Mapped[str | None] = mapped_column(ForeignKey("companies.ticker"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
