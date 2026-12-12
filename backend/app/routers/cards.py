"""Swipe cards for one user's interests."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import BAD_REQUEST, USER_NOT_FOUND
from app.models import Company, CompanyInterest, Dislike, EarningsCalendar, Like, User, UserInterest
from app.schemas import API_ERROR_RESPONSES, CardOut, CardsOut
from app.services.cards import (
    DislikedCompany,
    LikedCompany,
    index_company_interests,
    liked_display_name,
    order_feed_cards,
)
from app.services.ranking import clean_sub_theme

# ASCII digits only, with an optional leading minus. Unicode digits such as
# "١٠", and also "10.0", " 10", and "+10", are not this.
_CANONICAL_LIMIT = re.compile(r"-?[0-9]+")

router = APIRouter()

# Omitted `limit` stays 10, which is what main returns today.
DEFAULT_CARD_LIMIT = 10
MAX_CARD_LIMIT = 50


def _canonical_limit(request: Request) -> int:
    """One integer query value, or the default of 10 when limit is omitted."""
    values = request.query_params.getlist("limit")
    if not values:
        return DEFAULT_CARD_LIMIT
    if len(values) != 1 or _CANONICAL_LIMIT.fullmatch(values[0]) is None:
        raise HTTPException(status_code=422, detail=BAD_REQUEST)
    number = int(values[0])
    if number < 1 or number > MAX_CARD_LIMIT:
        raise HTTPException(status_code=422, detail=BAD_REQUEST)
    return number


@router.get("/cards", response_model=CardsOut, responses=API_ERROR_RESPONSES)
def get_cards(
    request: Request,
    user_id: str = Query(...),
    limit: int = Query(DEFAULT_CARD_LIMIT, ge=1, le=MAX_CARD_LIMIT),
    db: Session = Depends(get_db),
) -> CardsOut:
    # The Query int still rejects non-integers. This also rejects forms that
    # int() would accept, such as "10.0", " 10", or a repeated limit.
    limit = _canonical_limit(request)
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)

    interest_rows = db.query(UserInterest).filter(UserInterest.user_id == user_id).all()
    user_interests = {row.interest for row in interest_rows}
    if not user_interests:
        return CardsOut(cards=[])

    like_rows = db.query(Like).filter(Like.user_id == user_id).all()
    dislike_rows = db.query(Dislike).filter(Dislike.user_id == user_id).all()
    excluded = {row.ticker for row in like_rows}
    excluded.update(row.ticker for row in dislike_rows)

    links_by_ticker, tags_by_ticker = index_company_interests(db.query(CompanyInterest).all())

    swipe_tickers = {row.ticker for row in like_rows} | {row.ticker for row in dislike_rows}
    swiped: dict[str, Company] = {}
    if swipe_tickers:
        for company in db.query(Company).filter(Company.ticker.in_(swipe_tickers)).all():
            swiped[company.ticker] = company

    def _sub(ticker: str) -> str | None:
        company = swiped.get(ticker)
        if company is None:
            return None
        return clean_sub_theme(company.sub_theme)

    names = {ticker: liked_display_name(company) for ticker, company in swiped.items()}
    liked = [
        LikedCompany(
            ticker=row.ticker,
            company_name=names.get(row.ticker, row.ticker),
            created_at=row.created_at,
            tags=frozenset(tags_by_ticker.get(row.ticker, ())),
            sub_theme=_sub(row.ticker),
        )
        for row in like_rows
    ]
    disliked = [
        DislikedCompany(
            ticker=row.ticker,
            created_at=row.created_at,
            tags=frozenset(tags_by_ticker.get(row.ticker, ())),
            sub_theme=_sub(row.ticker),
        )
        for row in dislike_rows
    ]
    earnings = {row.ticker: row for row in db.query(EarningsCalendar).all()}

    query = db.query(Company).filter(Company.status == "active", Company.is_curated.is_(True))
    if excluded:
        query = query.filter(~Company.ticker.in_(excluded))
    companies = query.all()

    ordered = order_feed_cards(
        companies,
        links_by_ticker,
        tags_by_ticker,
        user_interests,
        liked,
        disliked,
        earnings,
        db=db,
        user_id=user_id,
    )
    return CardsOut(cards=[CardOut(**card) for card in ordered[:limit]])
