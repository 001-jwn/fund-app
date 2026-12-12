"""Living collections from cached quotes, earnings dates, and headlines.

This module only reads the database. It does not fetch quotes, news, or filings.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy.orm import Session

from app.interest_pills import PILL_BY_SLUG, legacy_labels_for_saved
from app.interests import label_for_interest, slug_for_label
from app.models import Company, CompanyInterest, CompanyInterestPill, Dislike, EarningsCalendar, UserInterest
from app.services.cards import liked_display_name
from app.services.catalysts import NEW_YORK, SKEW
from app.services.news import NO_RECENT_NEWS_MESSAGE, NO_RECENT_NEWS_SENTINEL
from app.services.sec_text import _ADVICE

MIN_ITEMS = 2
MAX_ITEMS = 5
MOVE_FLOOR = 2.0
EARNINGS_DAYS = 7
EARNINGS_FRESH = timedelta(days=2)
NEWS_FRESH = timedelta(hours=48)
_MARKET_OPEN = time(9, 30)

EARNINGS_ID = "earnings_week"
EARNINGS_NAME = "Upcoming results"
EARNINGS_SUBTITLE = "Expected to share quarterly results in the next 7 days, soonest first."
EARNINGS_HELPER = "Companies share their results every three months."

MOVING_ID = "moving"
MOVING_NAME = "Price moves"
MOVING_SUBTITLE = "Moved 2% or more, largest move first."

NEWS_ID = "in_news"
NEWS_NAME = "In the news"
NEWS_SUBTITLE = "A headline from the last 48 hours, newest first."

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_LIST_WORDS = re.compile(r"\b(?:top|best|hot|winners|losers)\b", re.IGNORECASE)
_RELATIVE_DAY = re.compile(r"\b(?:today|tomorrow)\b", re.IGNORECASE)
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def current_time() -> datetime:
    return datetime.now(timezone.utc)


def resolve_interest(raw: str | None) -> str | None:
    """Map a query value onto a canonical interest label.

    None means all picked interests. A slug or a display label both work.
    """
    if raw is None:
        return None
    label = label_for_interest(raw)
    if label is None:
        raise ValueError
    return label


def build_collections(
    session: Session,
    user_id: str,
    interest: str | None,
    now: datetime | None = None,
    *,
    pill: str | None = None,
) -> list[dict]:
    """One section per interest that has at least one visible collection.

    `pill` limits every living collection to companies tagged with that pill
    and titles the section with the pill's display label. With no interest
    and no pill, saved pill slugs map back to their parent groups.
    """
    moment = current_time() if now is None else _as_utc(now)
    disliked = {
        row[0]
        for row in session.query(Dislike.ticker).filter(Dislike.user_id == user_id).all()
    }
    if pill:
        companies = _active_companies_for_pill(session, pill, disliked)
        collections = _collections_for_companies(session, companies, moment)
        if not collections:
            return []
        return [{"interest": PILL_BY_SLUG[pill].label, "collections": collections}]
    if interest is None:
        picked = [
            row[0]
            for row in session.query(UserInterest.interest)
            .filter(UserInterest.user_id == user_id)
            .all()
        ]
        names = legacy_labels_for_saved(picked)
    else:
        names = [interest]
    sections = []
    for name in names:
        collections = _collections_for_interest(session, name, disliked, moment)
        if collections:
            sections.append({"interest": name, "collections": collections})
    return sections


def latest_trading_session_ny(now: datetime) -> date:
    """NY calendar date of the latest trading session as of `now`.

    Saturday uses Friday. Sunday uses Friday. Monday through Friday before
    9:30 AM ET use the previous weekday (Monday uses Friday). From 9:30 AM ET
    onward, the session date is that weekday.
    """
    local = _as_utc(now).astimezone(NEW_YORK)
    day = local.date()
    weekday = day.weekday()
    if weekday == 5:
        return day - timedelta(days=1)
    if weekday == 6:
        return day - timedelta(days=2)
    if local.time() < _MARKET_OPEN:
        return day - timedelta(days=3 if weekday == 0 else 1)
    return day


def _collections_for_interest(
    session: Session,
    interest: str,
    disliked: set[str],
    moment: datetime,
) -> list[dict]:
    companies = _active_companies(session, slug_for_label(interest), disliked)
    return _collections_for_companies(session, companies, moment)


def _collections_for_companies(
    session: Session,
    companies: list[Company],
    moment: datetime,
) -> list[dict]:
    if not companies:
        return []
    calendars = _calendars(session, [company.ticker for company in companies])
    collections = []
    earnings = _finish(
        EARNINGS_ID,
        EARNINGS_NAME,
        EARNINGS_SUBTITLE,
        EARNINGS_HELPER,
        _earnings_items(companies, calendars, moment),
        check_facts=True,
    )
    if earnings is not None:
        collections.append(earnings)
    moving = _finish(
        MOVING_ID,
        MOVING_NAME,
        MOVING_SUBTITLE,
        None,
        _moving_items(companies, moment),
        check_facts=True,
    )
    if moving is not None:
        collections.append(moving)
    news = _finish(
        NEWS_ID,
        NEWS_NAME,
        NEWS_SUBTITLE,
        None,
        _news_items(companies, moment),
        # Headlines are stored text. The advice guard covers our wrapper only.
        check_facts=False,
    )
    if news is not None:
        collections.append(news)
    return collections


def _active_companies_for_pill(session: Session, pill: str, disliked: set[str]) -> list[Company]:
    rows = (
        session.query(Company)
        .join(CompanyInterestPill, CompanyInterestPill.ticker == Company.ticker)
        .filter(
            CompanyInterestPill.pill == pill,
            Company.status == "active",
            Company.is_curated.is_(True),
        )
        .all()
    )
    chosen: list[Company] = []
    seen: set[str] = set()
    for company in rows:
        if company.ticker in seen or company.ticker in disliked:
            continue
        seen.add(company.ticker)
        chosen.append(company)
    return chosen


def _active_companies(session: Session, stored_interest: str, disliked: set[str]) -> list[Company]:
    rows = (
        session.query(Company)
        .join(CompanyInterest, CompanyInterest.ticker == Company.ticker)
        .filter(
            CompanyInterest.interest == stored_interest,
            Company.status == "active",
            Company.is_curated.is_(True),
        )
        .all()
    )
    chosen: list[Company] = []
    seen: set[str] = set()
    for company in rows:
        if company.ticker in seen or company.ticker in disliked:
            continue
        seen.add(company.ticker)
        chosen.append(company)
    return chosen


def _calendars(session: Session, tickers: list[str]) -> dict[str, EarningsCalendar]:
    if not tickers:
        return {}
    rows = session.query(EarningsCalendar).filter(EarningsCalendar.ticker.in_(tickers)).all()
    return {row.ticker: row for row in rows}


@dataclass
class _Item:
    ticker: str
    name: str
    fact_line: str
    stamp: datetime
    sort_key: tuple
    headline: str | None = None
    news_source: str | None = None
    news_date_label: str | None = None
    news_url: str | None = None

    def public(self) -> dict:
        return {
            "ticker": self.ticker,
            "name": self.name,
            "fact_line": self.fact_line,
            "headline": self.headline,
            "news_source": self.news_source,
            "news_date_label": self.news_date_label,
            "news_url": self.news_url,
        }


def _finish(
    collection_id: str,
    name: str,
    subtitle: str,
    helper: str | None,
    items: list[_Item],
    *,
    check_facts: bool,
) -> dict | None:
    if not _plain(name) or not _plain(subtitle):
        return None
    if helper is not None and not _plain(helper):
        return None
    kept = [item for item in items if not check_facts or _plain(item.fact_line)]
    if len(kept) < MIN_ITEMS:
        return None
    shown = kept[:MAX_ITEMS]
    oldest = min(item.stamp for item in shown)
    updated = _updated_label(oldest)
    if not _plain(updated):
        return None
    return {
        "id": collection_id,
        "name": name,
        "subtitle": subtitle,
        "updated_label": updated,
        "updated_at": _iso_utc(oldest),
        "helper": helper,
        "items": [item.public() for item in shown],
    }


def _earnings_items(
    companies: list[Company],
    calendars: dict[str, EarningsCalendar],
    moment: datetime,
) -> list[_Item]:
    today = moment.astimezone(NEW_YORK).date()
    end = today + timedelta(days=EARNINGS_DAYS)
    fresh_after = moment - EARNINGS_FRESH
    fresh_until = moment + SKEW
    items: list[_Item] = []
    for company in companies:
        try:
            row = calendars.get(company.ticker)
            if row is None:
                continue
            report = _parse_date(row.report_date)
            if report is None or report < today or report > end:
                continue
            fetched = _aware(row.fetched_at)
            if fetched is None or fetched < fresh_after or fetched > fresh_until:
                continue
            earnings_date = _weekday_label(report)
            fact_line = f"Expected to share results on {earnings_date}{_hour_clause(row.hour)}."
            items.append(
                _Item(
                    ticker=company.ticker,
                    name=_display_name(company),
                    fact_line=fact_line,
                    stamp=fetched,
                    sort_key=(report, company.ticker),
                )
            )
        except (ArithmeticError, InvalidOperation, OverflowError, OSError, TypeError, ValueError):
            continue
    items.sort(key=lambda item: item.sort_key)
    return items


def _moving_items(companies: list[Company], moment: datetime) -> list[_Item]:
    session_day = latest_trading_session_ny(moment)
    items: list[_Item] = []
    for company in companies:
        try:
            price = company.current_price
            pct = company.price_change_percent
            if not _finite(price) or price <= 0 or not _finite(pct):
                continue
            # Gate on the raw percent. 1.96 would display as 2.0 and stays out.
            if abs(pct) < MOVE_FLOOR:
                continue
            quote_day = _quote_ny_date(company.latest_quote_at, moment)
            if quote_day is None or quote_day != session_day:
                continue
            quote_at = _aware(company.latest_quote_at)
            if quote_at is None:
                continue
            shown = _percent_text(pct)
            quote_date = _weekday_label(quote_day)
            if pct > 0:
                fact_line = f"Up {shown}% on {quote_date}."
            else:
                fact_line = f"Down {shown}% on {quote_date}."
            items.append(
                _Item(
                    ticker=company.ticker,
                    name=_display_name(company),
                    fact_line=fact_line,
                    stamp=quote_at,
                    sort_key=(-abs(pct), company.ticker),
                )
            )
        except (ArithmeticError, InvalidOperation, OverflowError, OSError, TypeError, ValueError):
            continue
    items.sort(key=lambda item: item.sort_key)
    return items


def _news_items(companies: list[Company], moment: datetime) -> list[_Item]:
    items: list[_Item] = []
    for company in companies:
        try:
            headline = _headline(company.latest_news_headline)
            published = _published_at(company.latest_news_unix, moment)
            if headline is None or published is None:
                continue
            source = _source(company.latest_news_source)
            date_label = _month_day(published.astimezone(NEW_YORK).date())
            if source:
                fact_line = f'"{headline}" ({source}, {date_label}).'
            else:
                fact_line = f'"{headline}" ({date_label}).'
            unix = float(company.latest_news_unix)
            items.append(
                _Item(
                    ticker=company.ticker,
                    name=_display_name(company),
                    fact_line=fact_line,
                    stamp=published,
                    sort_key=(-unix, company.ticker),
                    headline=headline,
                    news_source=source,
                    news_date_label=date_label,
                    news_url=_http_url(company.latest_news_url),
                )
            )
        except (ArithmeticError, InvalidOperation, OverflowError, OSError, TypeError, ValueError):
            continue
    items.sort(key=lambda item: item.sort_key)
    return items


def _display_name(company: Company) -> str:
    name = liked_display_name(company)
    return name if isinstance(name, str) else ""


def _hour_clause(hour: object) -> str:
    token = (hour if isinstance(hour, str) else "").strip().lower()
    if token == "bmo":
        return ", before the market opens"
    if token == "amc":
        return ", after the market closes"
    return ""


def _parse_date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    text = value.strip()[:10]
    if _DATE.fullmatch(text) is None:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def _quote_ny_date(quote_at: object, moment: datetime) -> date | None:
    aware = _aware(quote_at)
    if aware is None or aware > moment + SKEW:
        return None
    local = aware.astimezone(NEW_YORK)
    if local.year < 1971:
        return None
    return local.date()


def _published_at(value: object, moment: datetime) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    try:
        published = datetime.fromtimestamp(float(value), tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    if published.astimezone(NEW_YORK).year < 1971:
        return None
    if published < moment - NEWS_FRESH or published > moment + SKEW:
        return None
    return published


def _headline(value: object) -> str | None:
    """Blank and sentinel headlines are hidden. Any other text is kept verbatim."""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not stripped or stripped in {NO_RECENT_NEWS_SENTINEL, NO_RECENT_NEWS_MESSAGE}:
        return None
    return value


def _source(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _http_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.startswith("http://") or text.startswith("https://"):
        return text
    return None


def _percent_text(pct: float) -> str:
    quantized = Decimal(str(pct)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{abs(quantized):.1f}"


def _weekday_label(day: date) -> str:
    return f"{_WEEKDAYS[day.weekday()]}, {_MONTHS[day.month - 1]} {day.day}"


def _month_day(day: date) -> str:
    return f"{_MONTHS[day.month - 1]} {day.day}"


def _updated_label(moment: datetime) -> str:
    local = _as_utc(moment).astimezone(NEW_YORK)
    hour = local.hour
    clock = hour % 12 or 12
    suffix = "AM" if hour < 12 else "PM"
    return (
        f"Updated {_WEEKDAYS[local.weekday()]}, {_MONTHS[local.month - 1]} {local.day}, "
        f"{clock}:{local.minute:02d} {suffix} ET"
    )


def _iso_utc(moment: datetime) -> str:
    return _as_utc(moment).isoformat()


def _plain(text: str) -> bool:
    """True when copy we wrote has no advice wording and no relative day."""
    if not text or _ADVICE.search(text) or _LIST_WORDS.search(text) or _RELATIVE_DAY.search(text):
        return False
    return True


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _aware(value: object) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    try:
        return _as_utc(value)
    except (OverflowError, OSError, TypeError, ValueError):
        return None


def _as_utc(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)
