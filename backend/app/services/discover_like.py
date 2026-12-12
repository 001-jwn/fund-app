"""Create a non-curated company when Discover likes a public stock.

The catalog swipe deck never includes these rows. A private directory
brand is rejected and no company row is written. Finnhub is consulted
only when a key is configured and live calls are allowed, which is never
during pytest and never when FINNHUB_API_KEY is unset.
"""

from __future__ import annotations

import math
import re

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.db import utcnow
from app.errors import COMPANY_NOT_FOUND, INVALID_TICKER, PRIVATE_COMPANY
from app.models import Company, DiscoverFinnhubCache
from app.services.discover import (
    _clean,
    _finnhub_call,
    _finnhub_enabled,
    _http_logo,
    _public_company_note,
    other_public_for_ticker,
    private_name_hit,
)
from app.services.finnhub import _price_from_quote

# US-listed symbols Discover can save from a client hint or a live profile.
US_TICKER = re.compile(r"^[A-Z]{1,5}(\.[A-Z])?$")
_FALLBACK_DESCRIPTION = "Publicly traded company."


def create_discover_company(
    db: Session,
    ticker: str,
    *,
    company_name: str | None = None,
    logo_url: str | None = None,
    current_price: float | None = None,
    price_change_percent: float | None = None,
    short_description: str | None = None,
) -> Company:
    """Insert one active, non-curated company for a Discover like.

    The ticker is already stripped and uppercased. Raises 400 for a blank
    or illegal symbol and for a private directory company, and 404 when
    nothing confirms a public company.
    """
    symbol = (ticker or "").strip().upper()
    if not symbol:
        raise HTTPException(status_code=400, detail=INVALID_TICKER)

    entry = other_public_for_ticker(symbol)
    if entry is None and US_TICKER.fullmatch(symbol) is None:
        raise HTTPException(status_code=400, detail=INVALID_TICKER)
    if entry is None and private_name_hit(symbol, company_name):
        raise HTTPException(status_code=400, detail=PRIVATE_COMPANY)

    hint_name = _clean_text(company_name, 255)
    hint_logo = _http_logo(logo_url)
    hint_description = _clean_text(short_description, 500)
    profile: dict | None = None
    if entry is not None:
        profile = _from_directory(entry)
    else:
        cached = _cached_profile(db, symbol)
        if cached is not None:
            profile = _from_cache(cached)
        elif hint_name is not None:
            profile = {
                "company_name": hint_name,
                "short_name": hint_name,
                "logo_url": None,
                "short_description": hint_description or _FALLBACK_DESCRIPTION,
                "current_price": None,
                "price_change_percent": None,
            }
        else:
            profile = _live_profile(symbol)

    if profile is None:
        raise HTTPException(status_code=404, detail=COMPANY_NOT_FOUND)
    if entry is None and private_name_hit(symbol, profile.get("company_name"), company_name):
        raise HTTPException(status_code=400, detail=PRIVATE_COMPANY)

    name = _clean_text(profile.get("company_name"), 255)
    if name is None:
        raise HTTPException(status_code=404, detail=COMPANY_NOT_FOUND)
    short = _clean_text(profile.get("short_name"), 255) or name
    description = _clean_text(profile.get("short_description"), 500) or hint_description
    if description is None:
        description = _FALLBACK_DESCRIPTION
    logo = _http_logo(profile.get("logo_url")) or hint_logo
    price, pct = _choose_price(
        current_price,
        price_change_percent,
        profile.get("current_price"),
        profile.get("price_change_percent"),
    )
    company = Company(
        ticker=symbol,
        company_name=name,
        short_name=short,
        short_description=description,
        logo_url=logo,
        status="active",
        is_curated=False,
        quarterly_summary=None,
        holder_count=None,
    )
    _store_price(company, price, pct)
    db.add(company)
    db.flush()
    return company


def _from_directory(entry) -> dict:
    brand = _clean_text(entry.brand, 255)
    parent = _clean_text(entry.parent_name, 255)
    name = parent or brand
    return {
        "company_name": name,
        "short_name": brand or name,
        "logo_url": _http_logo(entry.logo_url),
        "short_description": _clean_text(entry.note, 500) or _FALLBACK_DESCRIPTION,
        "current_price": None,
        "price_change_percent": None,
    }


def _from_cache(row: DiscoverFinnhubCache) -> dict:
    name = _clean_text(row.company_name, 255)
    return {
        "company_name": name,
        "short_name": name,
        "logo_url": _http_logo(row.logo_url),
        "short_description": _public_company_note(row.exchange, row.industry),
        "current_price": row.current_price,
        "price_change_percent": row.price_change_percent,
    }


def _cached_profile(db: Session, ticker: str) -> DiscoverFinnhubCache | None:
    rows = (
        db.query(DiscoverFinnhubCache)
        .filter(
            DiscoverFinnhubCache.ticker == ticker,
            DiscoverFinnhubCache.found.is_(True),
        )
        .all()
    )
    named = [row for row in rows if _clean_text(row.company_name, 255)]
    if not named:
        return None
    named.sort(key=lambda row: row.fetched_at or row.quote_fetched_at or utcnow(), reverse=True)
    return named[0]


def _live_profile(ticker: str) -> dict | None:
    """One profile, and a quote when the profile is real. No call when live is off."""
    if not _finnhub_enabled():
        return None
    kind, profile = _finnhub_call("stock/profile2", {"symbol": ticker})
    if kind != "ok" or not isinstance(profile, dict):
        return None
    name = _clean_text(_clean(profile.get("name")), 255)
    if name is None:
        return None
    reported = (_clean(profile.get("ticker")) or "").upper()
    if reported and reported != ticker:
        return None
    price = None
    pct = None
    quote_kind, quote = _finnhub_call("quote", {"symbol": ticker})
    if quote_kind == "ok" and isinstance(quote, dict):
        price, pct = _price_from_quote(quote)
    exchange = _clean(profile.get("exchange"))
    industry = _clean(profile.get("finnhubIndustry"))
    return {
        "company_name": name,
        "short_name": name,
        "logo_url": _http_logo(profile.get("logo")),
        "short_description": _public_company_note(exchange, industry),
        "current_price": price,
        "price_change_percent": pct,
    }


def _choose_price(hint_price, hint_pct, source_price, source_pct) -> tuple[float | None, float | None]:
    price = _positive_price(hint_price)
    if price is not None:
        return price, _finite_percent(hint_pct)
    return _positive_price(source_price), _finite_percent(source_pct)


def _store_price(company: Company, price: float | None, pct: float | None) -> None:
    """Store a usable quote. `latest_quote_at` is the price timestamp."""
    if price is None:
        company.current_price = None
        company.price_change_percent = None
        return
    stamp = utcnow()
    company.current_price = price
    company.price_change_percent = pct
    company.latest_quote_at = stamp
    company.data_updated_at = stamp


def _positive_price(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return float(value)


def _finite_percent(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value):
        return None
    return float(value)


def _clean_text(value, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text or re.search(r"[A-Za-z0-9]", text) is None:
        return None
    return text[:limit]
