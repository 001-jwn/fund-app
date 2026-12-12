"""Opt-in background refresh for stale quotes, news, and sparklines.

The thread starts only when FUND_BACKGROUND_REFRESH is exactly "1".
It stays off when that variable is unset, when FUND_OFFLINE is set, and
while pytest is running. Shutdown sets a stop event and joins the thread.

Quote and news fetches go through the shared Finnhub client, which keeps
calls 1.1 seconds apart. A failed ticker is logged and skipped. After the
pass, calm alerts are evaluated. A failure there does not kill the thread.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
from datetime import datetime, timedelta, timezone

from app import db as dbmod
from app.db import utcnow
from app.models import Company
from app.services.finnhub import TTL_NEWS, TTL_QUOTE
from app.services.sparklines import TTL_SECONDS

logger = logging.getLogger("fund.scheduler")

REFRESH_INTERVAL_SECONDS = 10 * 60
QUOTE_STALE_AFTER = timedelta(seconds=TTL_QUOTE)
NEWS_STALE_AFTER = timedelta(seconds=TTL_NEWS)
SPARKLINE_STALE_AFTER = timedelta(seconds=TTL_SECONDS)

_stop = threading.Event()
_thread: threading.Thread | None = None
_lock = threading.Lock()
_news_refreshed_at: dict[str, datetime] = {}


def _running_under_pytest() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST")) or "pytest" in sys.modules


def _offline() -> bool:
    flag = os.environ.get("FUND_OFFLINE", "").strip().lower()
    return flag in {"1", "true", "yes", "on"}


def background_refresh_enabled() -> bool:
    """True only for an explicit opt-in outside tests and offline mode."""
    if _running_under_pytest() or _offline():
        return False
    return os.environ.get("FUND_BACKGROUND_REFRESH", "").strip() == "1"


def stale_tickers(now: datetime | None = None) -> tuple[list[str], list[str], list[str]]:
    """Active tickers whose quote, news, or sparkline is due for a refresh."""
    moment = _naive_utc(now) if now is not None else utcnow()
    if dbmod.SessionLocal is None:
        return [], [], []
    session = dbmod.SessionLocal()
    try:
        rows = (
            session.query(Company)
            .filter(Company.status == "active", Company.is_curated.is_(True))
            .order_by(Company.ticker)
            .all()
        )
        quotes: list[str] = []
        news: list[str] = []
        sparks: list[str] = []
        for company in rows:
            if _is_stale(company.latest_quote_at, QUOTE_STALE_AFTER, moment):
                quotes.append(company.ticker)
            if _is_stale(_news_refreshed_at.get(company.ticker), NEWS_STALE_AFTER, moment):
                news.append(company.ticker)
            if _is_stale(company.sparkline_updated_at, SPARKLINE_STALE_AFTER, moment):
                sparks.append(company.ticker)
        return quotes, news, sparks
    except Exception:
        logger.exception("Could not list companies for background refresh")
        return [], [], []
    finally:
        session.close()


def refresh_stale_catalog(stop_event: threading.Event | None = None) -> None:
    """Refresh stale market data. Network stays inside the existing clients."""
    from app.services.live import _refresh_phase, should_fetch_live
    from app.services.sparklines import refresh_sparklines

    now = utcnow()
    quotes, news, sparks = stale_tickers(now)
    if should_fetch_live():
        for ticker in quotes:
            if _stopped(stop_event):
                return
            try:
                _refresh_phase(ticker, "quote")
            except Exception:
                logger.exception("Quote refresh failed for %s", ticker)
        for ticker in news:
            if _stopped(stop_event):
                return
            _news_refreshed_at[ticker] = now
            try:
                _refresh_phase(ticker, "news")
            except Exception:
                logger.exception("News refresh failed for %s", ticker)
    if _stopped(stop_event):
        return
    if not sparks:
        return
    try:
        refresh_sparklines(
            sparks,
            respect_stop=stop_event is not None,
            stop_event=stop_event,
        )
    except Exception:
        logger.exception("Sparkline refresh failed")


def run_refresh_cycle(stop_event: threading.Event | None = None) -> None:
    """One refresh pass, then calm alerts. Neither failure escapes."""
    try:
        refresh_stale_catalog(stop_event)
    except Exception:
        logger.exception("Background refresh cycle failed")
    if _stopped(stop_event):
        return
    try:
        from app.services.notifications import evaluate_calm_alerts

        evaluate_calm_alerts()
    except Exception:
        logger.exception("Calm alert evaluation failed")


def start_scheduler(interval_seconds: float | None = None) -> bool:
    """Start the daemon thread when background refresh is enabled."""
    global _thread
    interval = REFRESH_INTERVAL_SECONDS if interval_seconds is None else interval_seconds
    with _lock:
        if not background_refresh_enabled():
            return False
        if _thread is not None and _thread.is_alive():
            return False
        _stop.clear()
        _thread = threading.Thread(
            target=_loop,
            args=(interval,),
            name="fund-background-refresh",
            daemon=True,
        )
        _thread.start()
        return True


def stop_scheduler(timeout: float = 5.0) -> None:
    """Signal the thread to stop and wait for it to leave the cycle."""
    _stop.set()
    with _lock:
        thread = _thread
    if thread is not None and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=timeout)


def _loop(interval: float) -> None:
    while not _stop.is_set():
        try:
            run_refresh_cycle(_stop)
        except Exception:
            logger.exception("Background refresh cycle failed")
        if _stop.wait(interval):
            return


def _stopped(stop_event: threading.Event | None) -> bool:
    return stop_event is not None and stop_event.is_set()


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _is_stale(stamp: datetime | None, ttl: timedelta, now: datetime) -> bool:
    if stamp is None:
        return True
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(timezone.utc).replace(tzinfo=None)
    return now - stamp >= ttl
