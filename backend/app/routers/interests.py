"""Interest pill catalog and a user's saved categories or pills."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import USER_NOT_FOUND
from app.interest_pills import (
    ALLOWED_PILLS,
    INTEREST_GROUPS,
    canonical_stored,
    expand_user_interests_to_pills,
)
from app.models import Company, CompanyInterestPill, User, UserInterest
from app.routers.onboarding import normalize_selection
from app.schemas import (
    API_ERROR_RESPONSES,
    API_SERVER_RESPONSES,
    API_VALIDATION_RESPONSES,
    ApiErrorOut,
    InterestGroupOut,
    InterestPillOut,
    InterestPillsOut,
    OnboardingIn,
    UserInterestsOut,
)

router = APIRouter()

USER_INTERESTS_WRITE_RESPONSES = {
    404: {"model": ApiErrorOut},
    **API_VALIDATION_RESPONSES,
}


def _stored_interests(db: Session, user_id: str) -> list[str]:
    rows = db.query(UserInterest.interest).filter(UserInterest.user_id == user_id).all()
    return canonical_stored(row[0] for row in rows)


def _interests_out(user_id: str, stored: list[str]) -> UserInterestsOut:
    return UserInterestsOut(
        user_id=user_id,
        interests=stored,
        resolved_pills=expand_user_interests_to_pills(stored),
    )


@router.get("/interests/pills", response_model=InterestPillsOut, responses=API_SERVER_RESPONSES)
def list_pills(db: Session = Depends(get_db)) -> InterestPillsOut:
    counts = dict(
        db.query(CompanyInterestPill.pill, func.count(CompanyInterestPill.ticker))
        .join(Company, Company.ticker == CompanyInterestPill.ticker)
        .filter(Company.status == "active", Company.is_curated.is_(True))
        .group_by(CompanyInterestPill.pill)
        .all()
    )
    total = (
        db.query(Company)
        .filter(Company.status == "active", Company.is_curated.is_(True))
        .count()
    )
    groups = [
        InterestGroupOut(
            slug=group.slug,
            label=group.label,
            legacy_label=group.legacy_label,
            emoji=group.emoji,
            pills=[
                InterestPillOut(
                    slug=pill.slug,
                    label=pill.label,
                    emoji=pill.emoji,
                    group=pill.group,
                    stock_count=int(counts.get(pill.slug, 0)),
                )
                for pill in group.pills
            ],
        )
        for group in INTEREST_GROUPS
    ]
    return InterestPillsOut(
        total_pills=len(ALLOWED_PILLS),
        total_curated_stocks=total,
        groups=groups,
    )


@router.get(
    "/users/{user_id}/interests",
    response_model=UserInterestsOut,
    responses=API_ERROR_RESPONSES,
)
def get_user_interests(user_id: str, db: Session = Depends(get_db)) -> UserInterestsOut:
    if db.get(User, user_id) is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)
    return _interests_out(user_id, _stored_interests(db, user_id))


@router.put(
    "/users/{user_id}/interests",
    response_model=UserInterestsOut,
    responses=USER_INTERESTS_WRITE_RESPONSES,
)
def put_user_interests(
    user_id: str,
    body: OnboardingIn,
    db: Session = Depends(get_db),
) -> UserInterestsOut:
    if db.get(User, user_id) is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)
    chosen = normalize_selection(body.interests)
    db.query(UserInterest).filter(UserInterest.user_id == user_id).delete(synchronize_session=False)
    for interest in chosen:
        db.add(UserInterest(user_id=user_id, interest=interest))
    db.commit()
    return _interests_out(user_id, canonical_stored(chosen))
