"""Build the public card. holder_count is never included."""

from __future__ import annotations

import random
from datetime import datetime
from typing import NamedTuple

from sqlalchemy.orm import Session

from app.interests import ALLOWED_INTERESTS
from app.models import Company, CompanyInterest, UserInterest
from app.services.news import (
    NO_RECENT_NEWS_MESSAGE,
    NO_RECENT_NEWS_SENTINEL,
    clean_summary,
    format_news_date_label,
    format_quarter_label,
    news_http_url,
    news_published_at,
    news_source_text,
    trim_summary_to_complete_sentence,
)

DISCOVER_INTEREST = "Discover"
DISCOVER_WHY_LINE = "Saved from Discover"
from app.services.sparklines import points_for_card


def choose_interest_link(
    links: list[CompanyInterest],
    user_interests: set[str],
) -> CompanyInterest | None:
    """Pick the why-line for one interest the user actually picked.

    If several of the user's interests match, use the canonical interest
    order. The line is that row's why_line only — lines are never combined.
    """
    matching = [link for link in links if link.interest in user_interests]
    if not matching:
        return None
    order = {name: index for index, name in enumerate(ALLOWED_INTERESTS)}
    matching.sort(key=lambda link: order.get(link.interest, 99))
    return matching[0]


def user_interest_set(rows: list[UserInterest]) -> set[str]:
    return {row.interest for row in rows}


def company_is_curated(company: Company) -> bool:
    """True for seeded companies. NULL on a row from before the column still counts."""
    flag = getattr(company, "is_curated", True)
    if flag is None:
        return True
    return bool(flag)


def liked_display_name(company: Company) -> str:
    """Short name when it is set, otherwise the full company name."""
    short = (company.short_name or "").strip()
    if short:
        return short
    return company.company_name


def public_card(company: Company, link: CompanyInterest) -> dict:
    # updates imports this module, so the shared check is imported on use.
    from app.services.updates import price_for_display

    price_ok = price_for_display(company) is not None
    raw_headline = (company.latest_news_headline or "").strip()
    if raw_headline == NO_RECENT_NEWS_SENTINEL:
        news_status = "none"
        news_message = NO_RECENT_NEWS_MESSAGE
        headline = None
        summary = None
        news_date = None
        news_ok = False
    elif raw_headline:
        news_status = "ready"
        news_message = None
        headline = company.latest_news_headline
        # clean_summary trims to a sentence. Trim again so a cached fragment
        # cannot reach the card even if it skipped that path.
        summary = trim_summary_to_complete_sentence(
            clean_summary(company.latest_news_summary, headline)
        )
        news_date = company.latest_news_date
        news_ok = True
    else:
        news_status = "unavailable"
        news_message = None
        headline = None
        summary = None
        news_date = None
        news_ok = False
    if news_ok:
        source = news_source_text(company.latest_news_source)
        url = news_http_url(company.latest_news_url)
        published_at = news_published_at(company.latest_news_unix)
    else:
        summary = None
        source = None
        url = None
        published_at = None
    return {
        "ticker": company.ticker,
        "company_name": company.company_name,
        "short_name": (company.short_name or "").strip() or None,
        "short_description": company.short_description,
        "current_price": company.current_price if price_ok else None,
        "price_change_percent": company.price_change_percent if price_ok else None,
        "price_available": price_ok,
        "latest_news_headline": headline,
        "latest_news_summary": summary,
        "latest_news_date": news_date if news_ok else None,
        "news_date_label": format_news_date_label(news_date) if news_ok else None,
        "news_available": news_ok,
        "news_status": news_status,
        "news_message": news_message,
        "latest_news_source": source,
        "latest_news_url": url,
        "latest_news_published_at": published_at,
        "quarterly_summary": company.quarterly_summary,
        "last_quarter_date": company.last_quarter_date,
        "quarter_label": format_quarter_label(company.last_quarter_date),
        "why_line": link.why_line,
        "interest": link.interest,
        "logo_url": company.logo_url or None,
        "how_they_make_money": _copy_text(company.how_they_make_money),
        "bull_case": _copy_text(company.bull_case),
        "bear_case": _copy_text(company.bear_case),
        "sparkline_points": points_for_card(company.sparkline_json),
        "is_curated": company_is_curated(company),
        "interest_pills": [],
        "matched_pills": [],
    }


def _copy_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


class LikedCompany(NamedTuple):
    ticker: str
    company_name: str
    created_at: datetime | None
    tags: frozenset[str]
    sub_theme: str | None = None


class DislikedCompany(NamedTuple):
    ticker: str
    created_at: datetime | None
    tags: frozenset[str]
    sub_theme: str | None = None


def index_company_interests(
    rows: list[CompanyInterest],
) -> tuple[dict[str, list[CompanyInterest]], dict[str, set[str]]]:
    """Group every CompanyInterest row once: links for the why-line, tags for the score."""
    links_by_ticker: dict[str, list[CompanyInterest]] = {}
    tags_by_ticker: dict[str, set[str]] = {}
    for row in rows:
        links_by_ticker.setdefault(row.ticker, []).append(row)
        tags_by_ticker.setdefault(row.ticker, set()).add(row.interest)
    return links_by_ticker, tags_by_ticker


def because_liked_name(
    tags: set[str],
    card_interest: str,
    liked: list[LikedCompany],
    *,
    single_interest: bool,
) -> str | None:
    """Company name of the liked stock that shares the most tags with this card.

    Count every shared tag, including card_interest (the interest this card is
    shown for). A higher count wins. A tie uses the later Like.created_at, then
    ticker A to Z. None when no liked company shares any counted tag, which is
    when the feed score is 0.

    If the user picked exactly one interest, do not count card_interest. The
    hint stays empty when that shown interest is the only tag in common.
    """
    winner: LikedCompany | None = None
    winner_count = 0
    for like in liked:
        shared = tags & like.tags
        if single_interest:
            shared = shared - {card_interest}
        count = len(shared)
        if count == 0:
            continue
        if winner is None or _preferred_because(like, count, winner, winner_count):
            winner = like
            winner_count = count
    if winner is None:
        return None
    return winner.company_name


def _preferred_because(
    challenger: LikedCompany,
    challenger_count: int,
    winner: LikedCompany,
    winner_count: int,
) -> bool:
    if challenger_count != winner_count:
        return challenger_count > winner_count
    challenger_at = challenger.created_at
    winner_at = winner.created_at
    if challenger_at != winner_at:
        if challenger_at is None:
            return False
        if winner_at is None:
            return True
        return challenger_at > winner_at
    return challenger.ticker < winner.ticker


def order_feed_cards(
    companies: list[Company],
    links_by_ticker: dict[str, list[CompanyInterest]],
    tags_by_ticker: dict[str, set[str]],
    user_interests: set[str],
    liked: list[LikedCompany],
    disliked: list[DislikedCompany] | None = None,
    earnings_by_ticker: dict | None = None,
    *,
    db: Session | None = None,
    user_id: str | None = None,
    rng: random.Random | None = None,
    shuffle_seed: str | int | None = None,
) -> list[dict]:
    """Cards that match a picked interest, highest rank_score first.

    Equal scores break on the user id. When two or more interests are picked,
    mixing will not place the same interest twice in a row while another of
    those interests still has a card. `limit` is applied by the caller. Live
    points come from cached rows only. A collaborative lift is added only when
    FUND_COLLAB_SIGNALS is exactly "1".
    """
    from app.services.ranking import build_ranked_cards

    return build_ranked_cards(
        companies,
        links_by_ticker,
        tags_by_ticker,
        user_interests,
        liked,
        disliked,
        earnings_by_ticker,
        db=db,
        user_id=user_id,
        rng=rng,
        shuffle_seed=shuffle_seed,
    )
