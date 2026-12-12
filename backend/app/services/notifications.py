"""Calm push alerts for stocks a user liked. No network unless a sender is live.

A user gets a push only when alerts are enabled and an Expo token is stored.
Quiet hours use that user's timezone. The server sends at most two pushes
per local calendar day, and a repeated event_key is never sent again.

The default Expo POST is refused under pytest and when FUND_OFFLINE is set.
Tests pass their own sender and never leave the machine.
"""

from __future__ import annotations

import logging
import math
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db as dbmod
from app.db import utcnow
from app.models import (
    Company,
    EarningsCalendar,
    Like,
    NotificationDelivery,
    NotificationPreference,
    SecFiling,
)
from app.services.cards import liked_display_name
from app.services.sec_filings import SKIP_8K_TICKERS
from app.services.sec_text import _parse_accepted

logger = logging.getLogger("fund.notifications")

MAX_NOTIFICATIONS_PER_DAY = 2
BIG_MOVE_PERCENT = 5.0
FRESH_FILING = timedelta(hours=36)
FILING_SKEW = timedelta(minutes=5)
EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
DEFAULT_QUIET_START = "22:00"
DEFAULT_QUIET_END = "08:00"
DEFAULT_TIMEZONE = "America/New_York"

_HHMM = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_TYPE_ORDER = {"big_move": 0, "earnings": 1, "sec_filing": 2}

SendPush = Callable[[str, str, str], None]
ExpoPost = Callable[[str, dict], None]


@dataclass(frozen=True)
class PendingAlert:
    ticker: str
    event_type: str
    event_key: str
    title: str
    body: str


def valid_hhmm(value: object) -> bool:
    """True for a 24-hour HH:MM clock from 00:00 through 23:59."""
    return isinstance(value, str) and _HHMM.fullmatch(value.strip()) is not None


def valid_timezone(value: object) -> bool:
    """True when ZoneInfo accepts the IANA name."""
    if not isinstance(value, str):
        return False
    name = value.strip()
    if not name or len(name) > 80:
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return False
    return True


def in_quiet_hours(local_time: time, start: str, end: str) -> bool:
    """True when local_time is inside the quiet window.

    22:00–08:00 covers the overnight wrap. 12:00–14:00 is the same afternoon.
    The start minute is quiet. The end minute is not. Equal clocks are not
    a window. Invalid clocks are not quiet, so a bad stored row cannot block
    every later alert or crash the evaluator.
    """
    start_m = _minutes(start)
    end_m = _minutes(end)
    if start_m is None or end_m is None or start_m == end_m:
        return False
    current = local_time.hour * 60 + local_time.minute
    if start_m < end_m:
        return start_m <= current < end_m
    return current >= start_m or current < end_m


def push_transport_disabled() -> bool:
    """True when a real Expo POST must not run."""
    flag = os.environ.get("FUND_OFFLINE", "").strip().lower()
    if flag in {"1", "true", "yes", "on"}:
        return True
    if os.environ.get("PYTEST_CURRENT_TEST") or "pytest" in sys.modules:
        return True
    return False


def raise_for_expo_body(body: object) -> None:
    """Raise when Expo reports an error. The provider text stays off the exception."""
    data = body.get("data") if isinstance(body, dict) else None
    items = data if isinstance(data, list) else [data] if isinstance(data, dict) else []
    for item in items:
        if isinstance(item, dict) and item.get("status") == "error":
            raise RuntimeError("Push provider rejected the message")


def send_expo_push(token: str, title: str, body: str, *, post: ExpoPost | None = None) -> None:
    """POST one message to Expo. `post` replaces the HTTP call in tests."""
    message = {
        "to": token,
        "title": title,
        "body": body,
        "priority": "default",
    }
    sender = post or default_expo_post
    sender(EXPO_PUSH_URL, message)


def default_expo_post(url: str, payload: dict) -> None:
    """POST to Expo. Refused while tests or FUND_OFFLINE are on."""
    if push_transport_disabled():
        raise RuntimeError("Push delivery is disabled")
    import httpx

    response = httpx.post(url, json=payload, timeout=10.0)
    response.raise_for_status()
    raise_for_expo_body(response.json())


def evaluate_calm_alerts(*, now: datetime | None = None, send: SendPush | None = None) -> int:
    """Send due alerts. Returns how many deliveries were recorded.

    `send` is `send(token, title, body)`. When it raises, the failure is
    logged without the token and nothing is recorded as sent.
    """
    if dbmod.SessionLocal is None:
        return 0
    moment = _as_utc(now)
    sender = send or _send_default
    session = dbmod.SessionLocal()
    sent = 0
    try:
        prefs = (
            session.query(NotificationPreference)
            .filter(NotificationPreference.enabled.is_(True))
            .order_by(NotificationPreference.user_id)
            .all()
        )
        for pref in prefs:
            try:
                sent += _evaluate_user(session, pref, moment, sender)
            except Exception:
                session.rollback()
                logger.warning("Calm alert evaluation failed for a user")
    finally:
        session.close()
    return sent


def _send_default(token: str, title: str, body: str) -> None:
    send_expo_push(token, title, body)


def _evaluate_user(
    session: Session,
    pref: NotificationPreference,
    moment: datetime,
    send: SendPush,
) -> int:
    token = (pref.expo_push_token or "").strip()
    if not token:
        return 0
    try:
        zone = ZoneInfo(pref.timezone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        logger.warning("Skipping alerts for a user with an invalid timezone")
        return 0
    local = moment.astimezone(zone)
    if in_quiet_hours(local.time(), pref.quiet_hours_start, pref.quiet_hours_end):
        return 0

    user_id = pref.user_id
    day_start, day_end = _local_day_bounds(local)
    already_today = (
        session.query(NotificationDelivery)
        .filter(
            NotificationDelivery.user_id == user_id,
            NotificationDelivery.sent_at >= day_start,
            NotificationDelivery.sent_at < day_end,
        )
        .count()
    )
    remaining = MAX_NOTIFICATIONS_PER_DAY - already_today
    if remaining <= 0:
        return 0

    existing = {
        row[0]
        for row in session.query(NotificationDelivery.event_key)
        .filter(NotificationDelivery.user_id == user_id)
        .all()
    }
    alerts = _alerts_for_user(session, pref, local)
    alerts.sort(key=lambda item: (_TYPE_ORDER.get(item.event_type, 9), item.ticker, item.event_key))
    sent_at = moment.astimezone(timezone.utc).replace(tzinfo=None)
    recorded = 0
    for alert in alerts:
        if remaining <= 0:
            break
        if alert.event_key in existing:
            continue
        try:
            send(token, alert.title, alert.body)
        except Exception:
            logger.warning("Push delivery failed for %s", alert.ticker)
            continue
        session.add(
            NotificationDelivery(
                user_id=user_id,
                ticker=alert.ticker,
                event_type=alert.event_type,
                event_key=alert.event_key,
                title=alert.title,
                body=alert.body,
                sent_at=sent_at,
            )
        )
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            existing.add(alert.event_key)
            continue
        except Exception:
            session.rollback()
            logger.warning("Could not record a notification delivery for %s", alert.ticker)
            continue
        existing.add(alert.event_key)
        remaining -= 1
        recorded += 1
    return recorded


def _alerts_for_user(
    session: Session,
    pref: NotificationPreference,
    local: datetime,
) -> list[PendingAlert]:
    tickers = [
        str(row[0]).strip().upper()
        for row in session.query(Like.ticker).filter(Like.user_id == pref.user_id).all()
        if row[0]
    ]
    if not tickers:
        return []
    companies = {
        company.ticker: company
        for company in session.query(Company).filter(Company.ticker.in_(tickers)).all()
    }
    calendars = {
        row.ticker: row
        for row in session.query(EarningsCalendar).filter(EarningsCalendar.ticker.in_(tickers)).all()
    }
    filings = (
        session.query(SecFiling)
        .filter(SecFiling.ticker.in_(tickers))
        .all()
    )
    zone = local.tzinfo
    if not isinstance(zone, ZoneInfo):
        zone = ZoneInfo(DEFAULT_TIMEZONE)
    local_day = local.date().isoformat()
    moment = local.astimezone(timezone.utc)
    alerts: list[PendingAlert] = []
    for ticker in sorted(set(tickers)):
        company = companies.get(ticker)
        if company is None or company.status != "active":
            continue
        name = liked_display_name(company) or ticker
        if pref.alert_big_moves:
            move = _big_move(company, zone, local_day)
            if move is not None:
                direction, pct, quote_day = move
                alerts.append(
                    PendingAlert(
                        ticker=ticker,
                        event_type="big_move",
                        event_key=f"big_move:{ticker}:{quote_day}:{direction}",
                        title="Big move",
                        body=f"{name} is {direction} {abs(pct):.1f}%.",
                    )
                )
        if pref.alert_earnings:
            report_day = _report_day(calendars.get(ticker).report_date if calendars.get(ticker) else None)
            if report_day == local_day:
                alerts.append(
                    PendingAlert(
                        ticker=ticker,
                        event_type="earnings",
                        event_key=f"earnings:{ticker}:{report_day}",
                        title="Results",
                        body=f"{name} shared quarterly results.",
                    )
                )
        for filing in filings:
            if str(filing.ticker).strip().upper() != ticker:
                continue
            kind = _filing_kind(filing, moment)
            if kind is None:
                continue
            if kind == "earnings" and pref.alert_earnings:
                summary = _summary(filing)
                alerts.append(
                    PendingAlert(
                        ticker=ticker,
                        event_type="earnings",
                        event_key=f"earnings:{ticker}:{filing.accession}",
                        title="Results",
                        body=summary or f"{name} shared quarterly results.",
                    )
                )
            elif kind == "sec_filing" and pref.alert_sec_filings:
                summary = _summary(filing)
                if not summary:
                    continue
                alerts.append(
                    PendingAlert(
                        ticker=ticker,
                        event_type="sec_filing",
                        event_key=f"sec_filing:{filing.accession}",
                        title="SEC filing",
                        body=summary,
                    )
                )
    return alerts


def _big_move(company: Company, zone: ZoneInfo, local_day: str) -> tuple[str, float, str] | None:
    pct = company.price_change_percent
    if isinstance(pct, bool) or not isinstance(pct, (int, float)):
        return None
    if not math.isfinite(float(pct)) or abs(float(pct)) < BIG_MOVE_PERCENT:
        return None
    direction = "up" if float(pct) > 0 else "down"
    return direction, float(pct), _quote_day(company, zone, local_day)


def _quote_day(company: Company, zone: ZoneInfo, local_day: str) -> str:
    stamp = company.latest_quote_at
    if stamp is None:
        return local_day
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(zone).date().isoformat()


def _filing_kind(filing: SecFiling, moment: datetime) -> str | None:
    """'earnings' or 'sec_filing' when this row is a fresh material 8-K."""
    if not filing.verified:
        return None
    if (filing.form or "").strip() != "8-K":
        return None
    ticker = str(filing.ticker or "").strip().upper()
    if not ticker or ticker in SKIP_8K_TICKERS:
        return None
    when = _filing_moment(filing)
    if when is None or not _is_fresh(when, moment):
        return None
    category = (filing.h3_category or "").strip()
    if not category:
        return None
    if category == "earnings":
        return "earnings"
    return "sec_filing"


def _filing_moment(filing: SecFiling) -> datetime | None:
    parsed = _parse_accepted(filing.accepted_at)
    if parsed is not None:
        return parsed
    filed = _report_day(filing.filed_at)
    if filed is None:
        return None
    try:
        return datetime.fromisoformat(filed).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _is_fresh(when: datetime, moment: datetime) -> bool:
    return moment - FRESH_FILING <= when <= moment + FILING_SKEW


def _summary(filing: SecFiling) -> str:
    text = " ".join((filing.summary_plain or "").split())
    if len(text) <= 180:
        return text
    return text[:177].rstrip() + "..."


def _report_day(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) < 10 or text[4] != "-" or text[7] != "-":
        return None
    day = text[:10]
    try:
        datetime.fromisoformat(day)
    except ValueError:
        return None
    return day


def _minutes(value: str) -> int | None:
    if not valid_hhmm(value):
        return None
    hour, minute = value.strip().split(":")
    return int(hour) * 60 + int(minute)


def _as_utc(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _local_day_bounds(local: datetime) -> tuple[datetime, datetime]:
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    return (
        start.astimezone(timezone.utc).replace(tzinfo=None),
        end.astimezone(timezone.utc).replace(tzinfo=None),
    )


def preferences_defaults(user_id: str) -> dict:
    return {
        "user_id": user_id,
        "enabled": False,
        "quiet_hours_start": DEFAULT_QUIET_START,
        "quiet_hours_end": DEFAULT_QUIET_END,
        "timezone": DEFAULT_TIMEZONE,
        "alert_big_moves": True,
        "alert_earnings": True,
        "alert_sec_filings": True,
        "max_per_day": MAX_NOTIFICATIONS_PER_DAY,
        "has_push_token": False,
    }


def new_preferences(user_id: str) -> NotificationPreference:
    return NotificationPreference(
        user_id=user_id,
        expo_push_token=None,
        enabled=False,
        quiet_hours_start=DEFAULT_QUIET_START,
        quiet_hours_end=DEFAULT_QUIET_END,
        timezone=DEFAULT_TIMEZONE,
        alert_big_moves=True,
        alert_earnings=True,
        alert_sec_filings=True,
        updated_at=utcnow(),
    )
