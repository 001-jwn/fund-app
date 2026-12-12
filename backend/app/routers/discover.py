"""Offline brand search and cached barcode lookup."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import API_DISCOVER_RESPONSES, DiscoverBarcodeOut, DiscoverSearchOut
from app.services.discover import lookup_barcode, search_brands

router = APIRouter()


@router.get(
    "/discover/search",
    response_model=DiscoverSearchOut,
    responses=API_DISCOVER_RESPONSES,
)
def discover_search(
    q: str = Query(...),
    user_id: str | None = Query(default=None),
    limit: int = Query(default=8, ge=1, le=20),
    db: Session = Depends(get_db),
) -> dict:
    return search_brands(db, q, user_id=user_id, limit=limit)


@router.get(
    "/discover/barcode/{code}",
    response_model=DiscoverBarcodeOut,
    responses=API_DISCOVER_RESPONSES,
)
def discover_barcode(
    code: str,
    user_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    return lookup_barcode(db, code, user_id=user_id)
