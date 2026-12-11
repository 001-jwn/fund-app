"""1-month daily closes from Yahoo Finance. Fail soft. Never invent points.

Live fetches run only from the background refresh, and only when live market
data is on and FUN_D_SPARKLINE_LIVE is not "0". Card and collection reads
use the series already stored on the company row.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger("fund.sparklines")

# backend/app/services/sparklines.py -> backend/cache/sparklines
DEFAULT_CACHE_DIR = Path(__file__).resolve().parents[2] / "cache" / "sparklines"

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=1mo&interval=1d"
USER_AGENT = "Mozilla/5.0"
TIMEOUT_SECONDS = 10
TTL_SECONDS = 12 * 60 * 60
MIN_INTERVAL_SEC = 0.35
MAX_POINTS = 22
MIN_POINTS = 2

_TICKER = re.compile(r"[A-Z][A-Z0-9.]{0,9}")
_lock = threading.Lock()
_last_request_at = 0.0


def sparklines_live_enabled() -> bool:
    """True when Yahoo fetches are allowed.

    Live market data must be on, and FUN_D_SPARKLINE_LIVE must not be the
    string "0". Unset still allows fetches. Pytest sets the variable to "0".
    """
    if os.getenv("FUN_D_SPARKLINE_LIVE") == "0":
        return False
    from app.services.live import should_fetch_live

    return should_fetch_live()


def parse_yahoo_chart(payload: object) -> list[float] | None:
    """Chronological closes, rounded, capped at 22. None when fewer than 2.

    Nulls, non-numbers, non-positive numbers, and non-finite numbers are
    dropped. Nothing is interpolated or padded.
    """
    try:
        chart = payload["chart"]  # type: ignore[index]
        result = chart["result"][0]
        closes = result["indicators"]["quote"][0]["close"]
    except (TypeError, KeyError, IndexError):
        return None
    if not isinstance(closes, list):
        return None
    points = _finite_closes(closes)
    if len(points) > MAX_POINTS:
        points = points[-MAX_POINTS:]
    if len(points) < MIN_POINTS:
        return None
    return points


def points_for_card(raw: str | None) -> list[float]:
    """Cached closes for a card. Never fetches.

    A stored series is returned when it still has at least two real prices,
    including when live fetches are off. Anything shorter or unreadable is [].
    """
    points = _points_from_stored(raw)
    if len(points) < MIN_POINTS:
        return []
    if len(points) > MAX_POINTS:
        points = points[-MAX_POINTS:]
    return points


def fetch_yahoo_chart(ticker: str) -> list[float] | None:
    """GET one Yahoo chart. None on any HTTP, JSON, or parse failure.

    A failure does not invent points. The caller leaves the previous series.
    """
    symbol = ticker.strip().upper()
    if _TICKER.fullmatch(symbol) is None:
        return None
    url = CHART_URL.format(ticker=urllib.parse.quote(symbol))
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="GET")
    _throttle()
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                return None
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeError, OSError, ValueError):
        return None
    return parse_yahoo_chart(payload)


def refresh_sparklines(
    tickers: list[str],
    *,
    cache_dir: Path | None = None,
    respect_stop: bool = False,
    stop_event: threading.Event | None = None,
) -> None:
    """Fill Company.sparkline_json from the disk cache or Yahoo.

    Does nothing when live sparklines are off, so tests and offline runs
    make no network calls. A bad response leaves the stored series as it was.
    """
    if not sparklines_live_enabled():
        return
    directory = DEFAULT_CACHE_DIR if cache_dir is None else Path(cache_dir)
    for raw in tickers:
        if respect_stop and stop_event is not None and stop_event.is_set():
            return
        if not sparklines_live_enabled():
            return
        symbol = str(raw).strip().upper()
        if not symbol:
            continue
        try:
            loaded = _cached_or_fetch(symbol, directory)
            if loaded is None:
                continue
            points, updated_at, fresh = loaded
            _persist(symbol, points, updated_at, force_timestamp=fresh)
        except Exception:
            logger.exception("Sparkline refresh failed for %s", symbol)


def _cached_or_fetch(
    ticker: str,
    cache_dir: Path,
) -> tuple[list[float], datetime, bool] | None:
    cached = _read_cache(cache_dir, ticker)
    if cached is not None:
        points, fetched_at = cached
        return points, fetched_at, False
    points = fetch_yahoo_chart(ticker)
    if points is None:
        return None
    fetched_at = _write_cache(cache_dir, ticker, points)
    return points, fetched_at, True


def _finite_closes(closes: list) -> list[float]:
    points: list[float] = []
    for value in closes:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        number = float(value)
        if not math.isfinite(number) or number <= 0:
            continue
        points.append(round(number, 2))
    return points


def _points_from_stored(raw: str | None) -> list[float]:
    if not isinstance(raw, str) or not raw.strip():
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return _finite_closes(data)


def _cache_path(cache_dir: Path, ticker: str) -> Path:
    return cache_dir / f"{ticker}.json"


def _read_cache(cache_dir: Path, ticker: str) -> tuple[list[float], datetime] | None:
    path = _cache_path(cache_dir, ticker)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        expires_at = float(payload["expires_at"])
        if time.time() > expires_at:
            return None
        points = _finite_closes(payload["points"])
        if len(points) < MIN_POINTS:
            return None
        if len(points) > MAX_POINTS:
            points = points[-MAX_POINTS:]
        fetched_at = _utc_from_unix(float(payload["fetched_at"]))
    except (KeyError, TypeError, ValueError, json.JSONDecodeError, OSError):
        return None
    if fetched_at is None:
        return None
    return points, fetched_at


def _write_cache(cache_dir: Path, ticker: str, points: list[float]) -> datetime:
    cache_dir.mkdir(parents=True, exist_ok=True)
    now = time.time()
    payload = {
        "fetched_at": now,
        "expires_at": now + TTL_SECONDS,
        "points": points,
    }
    _cache_path(cache_dir, ticker).write_text(json.dumps(payload), encoding="utf-8")
    fetched_at = _utc_from_unix(now)
    if fetched_at is None:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    return fetched_at


def _utc_from_unix(value: float) -> datetime | None:
    if not math.isfinite(value):
        return None
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc).replace(tzinfo=None)
    except (OverflowError, OSError, ValueError):
        return None


def _throttle() -> None:
    global _last_request_at
    with _lock:
        now = time.monotonic()
        if _last_request_at:
            wait = MIN_INTERVAL_SEC - (now - _last_request_at)
            if wait > 0:
                time.sleep(wait)
                now = time.monotonic()
        _last_request_at = now


def _persist(ticker: str, points: list[float], updated_at: datetime, *, force_timestamp: bool) -> None:
    from app import db as dbmod
    from app.db import utcnow
    from app.models import Company

    if dbmod.SessionLocal is None:
        return
    encoded = json.dumps(points, separators=(",", ":"))
    session = dbmod.SessionLocal()
    try:
        company = session.get(Company, ticker)
        if company is None or company.status != "active":
            return
        same_series = company.sparkline_json == encoded
        if same_series and company.sparkline_updated_at is not None and not force_timestamp:
            return
        company.sparkline_json = encoded
        company.sparkline_updated_at = updated_at
        company.data_updated_at = utcnow()
        session.commit()
    except Exception:
        logger.exception("Could not store sparkline for %s", ticker)
        session.rollback()
    finally:
        session.close()
