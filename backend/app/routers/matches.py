"""Liked companies. Every like is a match in Milestone 1."""

from __future__ import annotations

import math
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import USER_NOT_FOUND
from app.interest_pills import canonical_pills, match_details
from app.models import Company, CompanyInterest, CompanyInterestPill, Like, Match, User, UserInterest
from app.schemas import API_ERROR_RESPONSES, MatchOut, MatchesOut
from app.services.cards import (
    DISCOVER_INTEREST,
    DISCOVER_WHY_LINE,
    choose_interest_link,
    company_is_curated,
    public_card,
)

router = APIRouter()


def _finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def stored_liked_price(value: object) -> float | None:
    """The snapshot as stored, when it is a finite number.

    Zero and negative stay visible so a bad row is not rewritten into a price.
    Missing and non-finite values stay None.
    """
    if not _finite_number(value):
        return None
    return float(value)


def pct_since_liked(
    liked_price: float | None,
    current_price: float | None,
    price_available: bool,
) -> float | None:
    """Percent move from the like snapshot to the price shown on the card.

    None unless the snapshot and the shown price are both finite and above
    zero and the card says the price is available. A hidden price is not
    turned into a percent, and a missing snapshot is not treated as zero.
    """
    if price_available is not True:
        return None
    if not _finite_number(liked_price) or not _finite_number(current_price):
        return None
    liked = float(liked_price)
    current = float(current_price)
    if liked <= 0 or current <= 0:
        return None
    moved = ((current - liked) / liked) * 100
    if not math.isfinite(moved):
        return None
    return round(moved, 2)


@router.get("/matches", response_model=MatchesOut, responses=API_ERROR_RESPONSES)
def get_matches(user_id: str = Query(...), db: Session = Depends(get_db)) -> MatchesOut:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)

    interest_rows = db.query(UserInterest).filter(UserInterest.user_id == user_id).all()
    user_interests = {row.interest for row in interest_rows}

    rows = (
        db.query(Match)
        .filter(Match.user_id == user_id)
        .order_by(Match.created_at.desc(), Match.ticker)
        .all()
    )
    liked_prices = {
        row.ticker: row.liked_price
        for row in db.query(Like).filter(Like.user_id == user_id).all()
    }

    pills_by_ticker: dict[str, list[str]] = {}
    if rows:
        tickers = [row.ticker for row in rows]
        for pill_row in db.query(CompanyInterestPill).filter(CompanyInterestPill.ticker.in_(tickers)).all():
            pills_by_ticker.setdefault(pill_row.ticker, []).append(pill_row.pill)

    matches: list[MatchOut] = []
    for match in rows:
        company = db.get(Company, match.ticker)
        if company is None:
            continue
        links = db.query(CompanyInterest).filter(CompanyInterest.ticker == company.ticker).all()
        pills = canonical_pills(pills_by_ticker.get(company.ticker, []))
        curated = company_is_curated(company)
        presented = match_details(
            user_interests,
            [link.interest for link in links],
            pills,
            {link.interest: link.why_line for link in links},
        )
        if presented is not None and curated:
            payload = public_card(
                company,
                SimpleNamespace(
                    interest=presented["score_interest"],
                    why_line=presented["why_line"],
                ),
            )
            payload["interest"] = presented["card_interest"]
            payload["interest_pills"] = list(presented["interest_pills"])
            payload["matched_pills"] = list(presented["matched_pills"])
        else:
            link = choose_interest_link(links, user_interests)
            if link is None and links:
                link = links[0]
            if link is None and curated:
                continue
            if link is None:
                link = SimpleNamespace(interest=DISCOVER_INTEREST, why_line=DISCOVER_WHY_LINE)
            payload = public_card(company, link)
            payload["interest_pills"] = list(pills) if curated else []
            payload["matched_pills"] = []
        if not curated:
            payload["why_line"] = DISCOVER_WHY_LINE
            payload["interest_pills"] = []
            payload["matched_pills"] = []
            if not links:
                payload["interest"] = DISCOVER_INTEREST
        payload["matched_at"] = match.created_at.isoformat() if match.created_at else ""
        # The card price is already hidden when it cannot be shown. Do not
        # read company.current_price again, or a stale cache would become a percent.
        payload["liked_price"] = stored_liked_price(liked_prices.get(match.ticker))
        payload["pct_since_liked"] = pct_since_liked(
            payload["liked_price"],
            payload["current_price"],
            payload["price_available"],
        )
        matches.append(MatchOut(**payload))

    return MatchesOut(matches=matches)
