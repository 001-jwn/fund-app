"""Calm alert registration and preferences. The token is never returned."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db, utcnow
from app.errors import BAD_REQUEST, USER_NOT_FOUND
from app.models import NotificationPreference, User
from app.schemas import (
    API_ERROR_RESPONSES,
    API_NOTIFICATION_RESPONSES,
    NotificationPreferencesIn,
    NotificationPreferencesOut,
    NotificationRegisterIn,
    NotificationRegisterOut,
)
from app.services.notifications import (
    MAX_NOTIFICATIONS_PER_DAY,
    new_preferences,
    preferences_defaults,
    valid_hhmm,
    valid_timezone,
)

router = APIRouter()

_WRITABLE = (
    "enabled",
    "quiet_hours_start",
    "quiet_hours_end",
    "timezone",
    "alert_big_moves",
    "alert_earnings",
    "alert_sec_filings",
)


@router.post(
    "/notifications/register",
    response_model=NotificationRegisterOut,
    responses=API_NOTIFICATION_RESPONSES,
)
def register_push_token(
    body: NotificationRegisterIn,
    db: Session = Depends(get_db),
) -> NotificationRegisterOut:
    user = db.get(User, body.user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)
    token = body.expo_push_token.strip()
    if not token:
        raise HTTPException(status_code=400, detail=BAD_REQUEST)
    row = db.get(NotificationPreference, body.user_id)
    if row is None:
        row = new_preferences(body.user_id)
        row.expo_push_token = token
        db.add(row)
    else:
        row.expo_push_token = token
        row.updated_at = utcnow()
    db.commit()
    return NotificationRegisterOut(ok=True, user_id=body.user_id, registered=True)


@router.get(
    "/notifications/preferences",
    response_model=NotificationPreferencesOut,
    responses=API_ERROR_RESPONSES,
)
def get_preferences(
    user_id: str = Query(...),
    db: Session = Depends(get_db),
) -> NotificationPreferencesOut:
    if db.get(User, user_id) is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)
    return _to_out(db.get(NotificationPreference, user_id), user_id)


@router.put(
    "/notifications/preferences",
    response_model=NotificationPreferencesOut,
    responses=API_NOTIFICATION_RESPONSES,
)
def put_preferences(
    body: NotificationPreferencesIn,
    db: Session = Depends(get_db),
) -> NotificationPreferencesOut:
    if db.get(User, body.user_id) is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)
    changes = body.model_dump(exclude_unset=True)
    _validate_changes(changes)
    row = db.get(NotificationPreference, body.user_id)
    if row is None:
        row = new_preferences(body.user_id)
        db.add(row)
    for key in _WRITABLE:
        if key not in changes or changes[key] is None:
            continue
        value = changes[key]
        if key in {"quiet_hours_start", "quiet_hours_end", "timezone"}:
            value = str(value).strip()
        setattr(row, key, value)
    row.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    return _to_out(row, body.user_id)


def _validate_changes(changes: dict) -> None:
    for key in ("quiet_hours_start", "quiet_hours_end"):
        if key not in changes or changes[key] is None:
            continue
        if not valid_hhmm(changes[key]):
            raise HTTPException(status_code=400, detail=BAD_REQUEST)
    if "timezone" in changes and changes["timezone"] is not None:
        if not valid_timezone(changes["timezone"]):
            raise HTTPException(status_code=400, detail=BAD_REQUEST)


def _to_out(row: NotificationPreference | None, user_id: str) -> NotificationPreferencesOut:
    if row is None:
        return NotificationPreferencesOut(**preferences_defaults(user_id))
    token = (row.expo_push_token or "").strip()
    return NotificationPreferencesOut(
        user_id=row.user_id,
        enabled=bool(row.enabled),
        quiet_hours_start=row.quiet_hours_start,
        quiet_hours_end=row.quiet_hours_end,
        timezone=row.timezone,
        alert_big_moves=bool(row.alert_big_moves),
        alert_earnings=bool(row.alert_earnings),
        alert_sec_filings=bool(row.alert_sec_filings),
        max_per_day=MAX_NOTIFICATIONS_PER_DAY,
        has_push_token=bool(token),
    )
