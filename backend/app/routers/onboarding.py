"""Create a user from the interests they picked. No login in Milestone 1."""

from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db, utcnow
from app.errors import PICK_ONE_INTEREST, UNKNOWN_INTEREST
from app.interest_pills import is_valid_interest_or_pill
from app.models import User, UserInterest
from app.schemas import API_VALIDATION_RESPONSES, OnboardingIn, OnboardingOut

router = APIRouter()


def normalize_selection(raw_interests) -> list[str]:
    """Trim, lowercase, and drop duplicates. 400 when empty or unknown."""
    chosen: list[str] = []
    for raw in raw_interests:
        interest = str(raw).strip().lower()
        if not is_valid_interest_or_pill(interest):
            raise HTTPException(status_code=400, detail=UNKNOWN_INTEREST)
        if interest not in chosen:
            chosen.append(interest)
    if not chosen:
        raise HTTPException(status_code=400, detail=PICK_ONE_INTEREST)
    return chosen


@router.post("/onboarding", response_model=OnboardingOut, responses=API_VALIDATION_RESPONSES)
def onboarding(body: OnboardingIn, db: Session = Depends(get_db)) -> OnboardingOut:
    chosen = normalize_selection(body.interests)
    user = User(id=str(uuid.uuid4()), created_at=utcnow())
    db.add(user)
    db.flush()
    for interest in chosen:
        db.add(UserInterest(user_id=user.id, interest=interest))
    db.commit()
    return OnboardingOut(user_id=user.id, interests=chosen)
