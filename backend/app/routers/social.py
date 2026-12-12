"""Handles, friends, the opt-in feed, share cards, and direct messages."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import BAD_REQUEST
from app.models import User, UserSession
from app.schemas import (
    API_SOCIAL_PUBLIC_RESPONSES,
    API_SOCIAL_READ_RESPONSES,
    API_SOCIAL_WRITE_RESPONSES,
    ActivityFeedOut,
    DirectMessageCreatedOut,
    DirectMessagesOut,
    FriendRequestIn,
    FriendRequestOut,
    FriendResolveIn,
    FriendsOut,
    LoginIn,
    MessageIn,
    ProfileUpdateIn,
    RegisterIn,
    SocialOkOut,
    SocialProfileOut,
    SocialSessionOut,
    StockShareOut,
    UserSearchOut,
)
from app.services.social import (
    accept_friend,
    activity_feed,
    authenticate,
    decline_friend,
    list_friends,
    list_messages,
    login_account,
    logout_account,
    register_account,
    request_friend,
    profile_dict,
    search_users,
    send_message,
    share_stock,
    update_profile,
)

router = APIRouter()

_LIMIT = re.compile(r"-?[0-9]+")


def current_auth(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> tuple[User, UserSession]:
    return authenticate(db, authorization)


def bounded_limit(raw: str | None, *, default: int, upper: int) -> int:
    """Clamp a limit query to 1..upper. Omitted uses default. Junk is 422."""
    if raw is None or raw.strip() == "":
        return default
    text = raw.strip()
    if _LIMIT.fullmatch(text) is None:
        raise HTTPException(status_code=422, detail=BAD_REQUEST)
    value = int(text)
    if value < 1:
        return 1
    if value > upper:
        return upper
    return value


@router.post("/social/register", response_model=SocialSessionOut, responses=API_SOCIAL_WRITE_RESPONSES)
def register(body: RegisterIn, db: Session = Depends(get_db)) -> dict:
    return register_account(
        db,
        handle=body.handle,
        password=body.password,
        display_name=body.display_name,
        user_id=body.user_id,
    )


@router.post("/social/login", response_model=SocialSessionOut, responses=API_SOCIAL_READ_RESPONSES)
def login(body: LoginIn, db: Session = Depends(get_db)) -> dict:
    return login_account(db, handle=body.handle, password=body.password)


@router.post("/social/logout", response_model=SocialOkOut, responses=API_SOCIAL_READ_RESPONSES)
def logout(
    auth: tuple[User, UserSession] = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict:
    _user, session_row = auth
    return logout_account(db, session_row)


@router.get("/social/me", response_model=SocialProfileOut, responses=API_SOCIAL_READ_RESPONSES)
def me(auth: tuple[User, UserSession] = Depends(current_auth)) -> dict:
    user, _session_row = auth
    return profile_dict(user)


@router.put("/social/me", response_model=SocialProfileOut, responses=API_SOCIAL_READ_RESPONSES)
def update_me(
    body: ProfileUpdateIn,
    auth: tuple[User, UserSession] = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict:
    user, _session_row = auth
    return update_profile(
        db,
        user,
        display_name=body.display_name,
        share_activity=body.share_activity,
    )


@router.get("/users/search", response_model=UserSearchOut, responses=API_SOCIAL_READ_RESPONSES)
def users_search(
    q: str | None = Query(default=None),
    auth: tuple[User, UserSession] = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict:
    user, _session_row = auth
    return search_users(db, user, q)


@router.post("/friends/request", response_model=FriendRequestOut, responses=API_SOCIAL_WRITE_RESPONSES)
def friend_request(
    body: FriendRequestIn,
    auth: tuple[User, UserSession] = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict:
    user, _session_row = auth
    return request_friend(db, user, handle=body.handle, target_user_id=body.target_user_id)


@router.post("/friends/accept", response_model=FriendRequestOut, responses=API_SOCIAL_WRITE_RESPONSES)
def friend_accept(
    body: FriendResolveIn,
    auth: tuple[User, UserSession] = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict:
    user, _session_row = auth
    return accept_friend(db, user, request_id=body.request_id, handle=body.handle)


@router.post("/friends/decline", response_model=SocialOkOut, responses=API_SOCIAL_WRITE_RESPONSES)
def friend_decline(
    body: FriendResolveIn,
    auth: tuple[User, UserSession] = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict:
    user, _session_row = auth
    return decline_friend(db, user, request_id=body.request_id, handle=body.handle)


@router.get("/friends", response_model=FriendsOut, responses=API_SOCIAL_READ_RESPONSES)
def friends(
    auth: tuple[User, UserSession] = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict:
    user, _session_row = auth
    return list_friends(db, user)


@router.get("/social/feed", response_model=ActivityFeedOut, responses=API_SOCIAL_READ_RESPONSES)
def feed(
    limit: str | None = Query(default=None),
    auth: tuple[User, UserSession] = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict:
    user, _session_row = auth
    return activity_feed(db, user, bounded_limit(limit, default=30, upper=50))


@router.get(
    "/social/share/stock/{ticker}",
    response_model=StockShareOut,
    responses=API_SOCIAL_PUBLIC_RESPONSES,
)
def share_stock_card(ticker: str, db: Session = Depends(get_db)) -> dict:
    return share_stock(db, ticker)


@router.get("/social/messages", response_model=DirectMessagesOut, responses=API_SOCIAL_READ_RESPONSES)
def get_messages(
    with_user_id: str | None = Query(default=None),
    limit: str | None = Query(default=None),
    auth: tuple[User, UserSession] = Depends(current_auth),
    db: Session = Depends(get_db),
):
    user, _session_row = auth
    payload = list_messages(
        db,
        user,
        with_user_id=with_user_id,
        limit=bounded_limit(limit, default=50, upper=100),
    )
    # Return the dict as written so a thread list omits `messages` and a
    # thread omits `threads`, while null fields inside a message stay present.
    return JSONResponse(payload)


@router.post(
    "/social/messages",
    response_model=DirectMessageCreatedOut,
    responses=API_SOCIAL_WRITE_RESPONSES,
)
def post_message(
    body: MessageIn,
    auth: tuple[User, UserSession] = Depends(current_auth),
    db: Session = Depends(get_db),
) -> dict:
    user, _session_row = auth
    return send_message(
        db,
        user,
        recipient_user_id=body.recipient_user_id,
        recipient_handle=body.recipient_handle,
        body=body.body,
        ticker=body.ticker,
    )
