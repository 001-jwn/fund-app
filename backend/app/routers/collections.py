"""Living collections for one user. Reads the cache only."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import UNKNOWN_INTEREST, USER_NOT_FOUND
from app.interest_pills import pill_slug_from_text
from app.models import User
from app.schemas import COLLECTIONS_ERROR_RESPONSES, CollectionsOut
from app.services.collections import build_collections, resolve_interest
from app.services.live import finnhub_mode_label

router = APIRouter()


@router.get("/collections", response_model=CollectionsOut, responses=COLLECTIONS_ERROR_RESPONSES)
def get_collections(
    user_id: str = Query(...),
    interest: str | None = Query(default=None),
    pill: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> CollectionsOut:
    if db.get(User, user_id) is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)
    pill_slug = None
    if pill is not None:
        pill_slug = pill_slug_from_text(pill)
        if pill_slug is None:
            raise HTTPException(status_code=400, detail=UNKNOWN_INTEREST)
    chosen = None
    if interest is not None:
        try:
            chosen = resolve_interest(interest)
        except ValueError:
            as_pill = pill_slug_from_text(interest)
            if as_pill is None:
                raise HTTPException(status_code=400, detail=UNKNOWN_INTEREST) from None
            if pill_slug is None:
                pill_slug = as_pill
    # Validate first so a bad user or interest still 404s or 400s when live data is off.
    if finnhub_mode_label() != "on":
        return CollectionsOut(sections=[])
    if pill_slug:
        return CollectionsOut(sections=build_collections(db, user_id, None, pill=pill_slug))
    return CollectionsOut(sections=build_collections(db, user_id, chosen))
