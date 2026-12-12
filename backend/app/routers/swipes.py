"""Like creates a match. Dislike hides the company and drops a match. Unlike drops a match only."""

from __future__ import annotations

import math

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db, utcnow
from app.errors import COMPANY_NOT_ACTIVE, COMPANY_NOT_FOUND, OUTSIDE_INTERESTS, USER_NOT_FOUND
from app.models import (
    Alert,
    AlertBaseline,
    Company,
    CompanyInterest,
    Dislike,
    Like,
    Match,
    User,
    UserInterest,
)
from app.schemas import API_ERROR_RESPONSES, API_SWIPE_RESPONSES, SwipeIn, SwipeOut

router = APIRouter()


def _user_and_company(db: Session, user_id: str, ticker: str) -> tuple[User, Company, str]:
    ticker = ticker.strip().upper()
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)
    company = db.get(Company, ticker)
    if company is None:
        raise HTTPException(status_code=404, detail=COMPANY_NOT_FOUND)
    if company.status != "active":
        raise HTTPException(status_code=400, detail=COMPANY_NOT_ACTIVE)
    _require_user_interest(db, user_id, ticker)
    return user, company, ticker


def _known_user_and_company(db: Session, user_id: str, ticker: str) -> tuple[User, Company, str]:
    """User and company must exist. No interest check and no active check."""
    ticker = ticker.strip().upper()
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)
    company = db.get(Company, ticker)
    if company is None:
        raise HTTPException(status_code=404, detail=COMPANY_NOT_FOUND)
    return user, company, ticker


def _snapshot_liked_price(price: object) -> float | None:
    """Cached price stored on a new like. None unless it is finite and above zero."""
    if isinstance(price, bool) or not isinstance(price, (int, float)):
        return None
    if not math.isfinite(price) or price <= 0:
        return None
    return float(price)


def _discover_like_target(db: Session, user_id: str, ticker: str) -> tuple[User, Company, str]:
    """User and an active company. Discover likes skip the interest check."""
    ticker = ticker.strip().upper()
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)
    company = db.get(Company, ticker)
    if company is None:
        raise HTTPException(status_code=404, detail=COMPANY_NOT_FOUND)
    if company.status != "active":
        raise HTTPException(status_code=400, detail=COMPANY_NOT_ACTIVE)
    return user, company, ticker


def _require_user_interest(db: Session, user_id: str, ticker: str) -> None:
    user_interests = {
        row.interest for row in db.query(UserInterest).filter(UserInterest.user_id == user_id).all()
    }
    company_interests = {
        row.interest for row in db.query(CompanyInterest).filter(CompanyInterest.ticker == ticker).all()
    }
    if not user_interests.intersection(company_interests):
        raise HTTPException(status_code=400, detail=OUTSIDE_INTERESTS)


@router.post("/like", response_model=SwipeOut, responses=API_SWIPE_RESPONSES)
def like(body: SwipeIn, db: Session = Depends(get_db)) -> SwipeOut:
    if body.source == "discover":
        _user, company, ticker = _discover_like_target(db, body.user_id, body.ticker)
    else:
        _user, company, ticker = _user_and_company(db, body.user_id, body.ticker)

    db.query(Dislike).filter(Dislike.user_id == body.user_id, Dislike.ticker == ticker).delete(
        synchronize_session=False
    )
    # A repeat like keeps the original snapshot. Unlike or dislike deletes the
    # row, so the next like stores whatever the cache says then.
    if db.get(Like, (body.user_id, ticker)) is None:
        db.add(
            Like(
                user_id=body.user_id,
                ticker=ticker,
                created_at=utcnow(),
                liked_price=_snapshot_liked_price(company.current_price),
            )
        )
    if db.get(Match, (body.user_id, ticker)) is None:
        db.add(Match(user_id=body.user_id, ticker=ticker, created_at=utcnow()))
    db.commit()
    return SwipeOut(ok=True, user_id=body.user_id, ticker=ticker, matched=True)


@router.post("/dislike", response_model=SwipeOut, responses=API_SWIPE_RESPONSES)
def dislike(body: SwipeIn, db: Session = Depends(get_db)) -> SwipeOut:
    _user, _company, ticker = _user_and_company(db, body.user_id, body.ticker)

    db.query(Like).filter(Like.user_id == body.user_id, Like.ticker == ticker).delete(
        synchronize_session=False
    )
    db.query(Match).filter(Match.user_id == body.user_id, Match.ticker == ticker).delete(
        synchronize_session=False
    )
    if db.get(Dislike, (body.user_id, ticker)) is None:
        db.add(Dislike(user_id=body.user_id, ticker=ticker, created_at=utcnow()))
    db.commit()
    return SwipeOut(ok=True, user_id=body.user_id, ticker=ticker, matched=False)


@router.post("/unlike", response_model=SwipeOut, responses=API_ERROR_RESPONSES)
def unlike(body: SwipeIn, db: Session = Depends(get_db)) -> SwipeOut:
    _user, _company, ticker = _known_user_and_company(db, body.user_id, body.ticker)

    db.query(Like).filter(Like.user_id == body.user_id, Like.ticker == ticker).delete(
        synchronize_session=False
    )
    db.query(Match).filter(Match.user_id == body.user_id, Match.ticker == ticker).delete(
        synchronize_session=False
    )
    db.query(Alert).filter(Alert.user_id == body.user_id, Alert.ticker == ticker).delete(
        synchronize_session=False
    )
    db.query(AlertBaseline).filter(
        AlertBaseline.user_id == body.user_id, AlertBaseline.ticker == ticker
    ).delete(synchronize_session=False)
    db.commit()
    return SwipeOut(ok=True, user_id=body.user_id, ticker=ticker, matched=False)
