"""Living collections for one user. Reads the cache only."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import UNKNOWN_INTEREST, USER_NOT_FOUND
from app.models import User
from app.schemas import COLLECTIONS_ERROR_RESPONSES, CollectionsOut
from app.services.collections import build_collections, resolve_interest
from app.services.live import finnhub_mode_label

router = APIRouter()


@router.get("/collections", response_model=CollectionsOut, responses=COLLECTIONS_ERROR_RESPONSES)
def get_collections(
    user_id: str = Query(...),
    interest: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> CollectionsOut:
    if db.get(User, user_id) is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)
    try:
        chosen = resolve_interest(interest)
    except ValueError:
        raise HTTPException(status_code=400, detail=UNKNOWN_INTEREST) from None
    # Validate first so a bad user or interest still 404s or 400s when live data is off.
    if finnhub_mode_label() != "on":
        return CollectionsOut(sections=[])
    return CollectionsOut(sections=build_collections(db, user_id, chosen))
