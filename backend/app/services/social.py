"""Accounts, friends, the opt-in feed, and direct messages.

Passwords and session tokens are never logged and never stored in the clear.
Activity is included only for accepted friends who turned sharing on.
"""

from __future__ import annotations

import hashlib
import re
import uuid

from fastapi import HTTPException
from sqlalchemy import and_, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import utcnow
from app.errors import (
    ACCOUNT_ALREADY_CLAIMED,
    ALREADY_FRIENDS,
    AUTH_REQUIRED,
    BAD_REQUEST,
    CANNOT_ADD_YOURSELF,
    COMPANY_NOT_FOUND,
    FRIEND_RESOLVE_REQUIRED,
    FRIEND_TARGET_REQUIRED,
    HANDLE_ALREADY_TAKEN,
    INVALID_HANDLE,
    MESSAGE_REQUIRED,
    MESSAGE_TOO_LONG,
    NOT_A_FRIEND,
    NOT_FOUND,
    PASSWORD_TOO_SHORT,
    PERSON_NOT_FOUND,
    RECIPIENT_REQUIRED,
    REQUEST_PENDING,
    SERVER_ERROR,
    USER_NOT_FOUND,
)
from app.interests import ALLOWED_INTERESTS
from app.models import (
    Company,
    CompanyInterest,
    DirectMessage,
    Friendship,
    Like,
    User,
    UserSession,
)
from app.services.cards import company_is_curated
from app.services.passwords import (
    dummy_password_hash,
    hash_password,
    new_session_token,
    verify_password,
)

_HANDLE = re.compile(r"^[a-z0-9_]{3,24}$")
_MESSAGE_MAX = 1000
_PENDING = "pending"
_ACCEPTED = "accepted"


def canonical_handle(raw: object) -> str | None:
    """Lowercase handle with whitespace and leading @ removed, or None."""
    if not isinstance(raw, str):
        return None
    handle = raw.strip()
    while handle.startswith("@"):
        handle = handle[1:]
    handle = handle.strip().lower()
    if _HANDLE.fullmatch(handle) is None:
        return None
    return handle


def normalize_search(raw: str | None) -> str:
    """Search text with whitespace and a leading @ removed."""
    text = (raw or "").strip()
    while text.startswith("@"):
        text = text[1:]
    return text.strip().lower()


def authenticate(db: Session, authorization: str | None) -> tuple[User, UserSession]:
    """User for a Bearer token. 401 when it is missing, unknown, or revoked."""
    token = _bearer_token(authorization)
    if token is None:
        raise HTTPException(status_code=401, detail=AUTH_REQUIRED)
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    row = db.query(UserSession).filter(UserSession.token_hash == digest).one_or_none()
    if row is None or row.revoked_at is not None:
        raise HTTPException(status_code=401, detail=AUTH_REQUIRED)
    user = db.get(User, row.user_id)
    if user is None:
        raise HTTPException(status_code=401, detail=AUTH_REQUIRED)
    return user, row


def register_account(
    db: Session,
    *,
    handle: str,
    password: str,
    display_name: str | None,
    user_id: str | None,
) -> dict:
    canonical = canonical_handle(handle)
    if canonical is None:
        raise HTTPException(status_code=400, detail=INVALID_HANDLE)
    if not isinstance(password, str) or len(password) < 6:
        raise HTTPException(status_code=400, detail=PASSWORD_TOO_SHORT)
    name = (display_name or "").strip() or canonical
    claimed_id = _clean(user_id)
    if claimed_id is not None:
        user = db.get(User, claimed_id)
        if user is None:
            raise HTTPException(status_code=404, detail=USER_NOT_FOUND)
        if (user.handle or "").strip() or user.password_hash:
            raise HTTPException(status_code=409, detail=ACCOUNT_ALREADY_CLAIMED)
    else:
        user = User(id=str(uuid.uuid4()), created_at=utcnow(), share_activity=False)
        db.add(user)

    taken = db.query(User).filter(User.handle == canonical).one_or_none()
    if taken is not None and taken.id != user.id:
        db.rollback()
        raise HTTPException(status_code=409, detail=HANDLE_ALREADY_TAKEN)

    user.handle = canonical
    user.display_name = name
    user.password_hash = hash_password(password)
    user.share_activity = False
    token, token_hash = new_session_token()
    db.add(UserSession(user_id=user.id, token_hash=token_hash, created_at=utcnow()))
    _commit(db, HANDLE_ALREADY_TAKEN)
    return {"session_token": token, "profile": profile_dict(user)}


def login_account(db: Session, *, handle: str, password: str) -> dict:
    """Same 401 for an unknown handle and a wrong password."""
    canonical = canonical_handle(handle) if isinstance(handle, str) else None
    user = None
    if canonical is not None:
        user = db.query(User).filter(User.handle == canonical).one_or_none()
    stored = user.password_hash if user is not None else None
    candidate = password if isinstance(password, str) else ""
    if not stored:
        verify_password(candidate, dummy_password_hash())
        raise HTTPException(status_code=401, detail=AUTH_REQUIRED)
    if not verify_password(candidate, stored):
        raise HTTPException(status_code=401, detail=AUTH_REQUIRED)
    return _issue_session(db, user)


def logout_account(db: Session, session_row: UserSession) -> dict:
    session_row.revoked_at = utcnow()
    db.commit()
    return {"ok": True}


def update_profile(
    db: Session,
    user: User,
    *,
    display_name: str | None,
    share_activity: bool | None,
) -> dict:
    if isinstance(display_name, str):
        name = display_name.strip()
        user.display_name = name or (user.handle or "")
    if isinstance(share_activity, bool):
        user.share_activity = share_activity
    db.commit()
    return profile_dict(user)


def profile_dict(user: User) -> dict:
    handle = user.handle or ""
    created = user.created_at.isoformat() if user.created_at is not None else ""
    return {
        "user_id": user.id,
        "handle": handle,
        "display_name": user.display_name or handle,
        "share_activity": bool(user.share_activity),
        "created_at": created,
    }


def search_users(db: Session, me: User, q: str | None) -> dict:
    needle = normalize_search(q)
    if not needle:
        return {"users": []}
    pattern = _like_pattern(needle)
    rows = (
        db.query(User)
        .filter(User.handle.is_not(None))
        .filter(User.id != me.id)
        .filter(
            or_(
                func.lower(User.handle).like(pattern, escape="\\"),
                func.lower(func.coalesce(User.display_name, "")).like(pattern, escape="\\"),
            )
        )
        .order_by(func.lower(User.handle).asc(), User.id.asc())
        .limit(20)
        .all()
    )
    links = _friendships_for(db, me.id)
    users = []
    for row in rows:
        handle = (row.handle or "").strip()
        if not handle:
            continue
        users.append(
            {
                "user_id": row.id,
                "handle": handle,
                "display_name": row.display_name or handle,
                "friendship_status": _status_name(links.get(row.id), me.id),
            }
        )
    return {"users": users}


def request_friend(
    db: Session,
    me: User,
    *,
    handle: str | None,
    target_user_id: str | None,
) -> dict:
    target = _resolve_person(
        db,
        handle=handle,
        user_id=target_user_id,
        missing_detail=FRIEND_TARGET_REQUIRED,
    )
    if target.id == me.id:
        raise HTTPException(status_code=400, detail=CANNOT_ADD_YOURSELF)
    existing = _pair(db, me.id, target.id)
    now = utcnow()
    if existing is not None:
        if existing.status == _ACCEPTED:
            raise HTTPException(status_code=409, detail=ALREADY_FRIENDS)
        if existing.requester_id == me.id:
            raise HTTPException(status_code=409, detail=REQUEST_PENDING)
        existing.status = _ACCEPTED
        existing.updated_at = now
        _commit(db, REQUEST_PENDING)
        return {
            "ok": True,
            "friendship": _friendship_out(existing, target, "incoming"),
        }
    row = Friendship(
        requester_id=me.id,
        addressee_id=target.id,
        status=_PENDING,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    _commit(db, REQUEST_PENDING)
    db.refresh(row)
    return {"ok": True, "friendship": _friendship_out(row, target, "outgoing")}


def accept_friend(
    db: Session,
    me: User,
    *,
    request_id: int | None,
    handle: str | None,
) -> dict:
    row, other = _incoming_pending(db, me, request_id=request_id, handle=handle)
    row.status = _ACCEPTED
    row.updated_at = utcnow()
    _commit(db, REQUEST_PENDING)
    return {"ok": True, "friendship": _friendship_out(row, other, "incoming")}


def decline_friend(
    db: Session,
    me: User,
    *,
    request_id: int | None,
    handle: str | None,
) -> dict:
    row = _friendship_to_remove(db, me, request_id=request_id, handle=handle)
    db.delete(row)
    db.commit()
    return {"ok": True}


def list_friends(db: Session, me: User) -> dict:
    rows = (
        db.query(Friendship)
        .filter(or_(Friendship.requester_id == me.id, Friendship.addressee_id == me.id))
        .all()
    )
    other_ids = [
        row.addressee_id if row.requester_id == me.id else row.requester_id for row in rows
    ]
    users = _users_by_id(db, other_ids)
    friends: list[dict] = []
    incoming: list[dict] = []
    outgoing: list[dict] = []
    for row in rows:
        other_id = row.addressee_id if row.requester_id == me.id else row.requester_id
        other = users.get(other_id)
        if other is None:
            continue
        entry = _friend_entry(row, other, accepted=row.status == _ACCEPTED)
        if row.status == _ACCEPTED:
            friends.append(entry)
        elif row.requester_id == me.id:
            outgoing.append(entry)
        else:
            incoming.append(entry)
    for bucket in (friends, incoming, outgoing):
        bucket.sort(key=lambda item: (item["since"], item["request_id"]), reverse=True)
    return {
        "friends": friends,
        "incoming_requests": incoming,
        "outgoing_requests": outgoing,
    }


def activity_feed(db: Session, me: User, limit: int) -> dict:
    """Likes from accepted friends who opted in. Never the viewer or anyone else."""
    friend_ids = _accepted_ids(db, me.id)
    if not friend_ids:
        return {"items": []}
    sharers = [
        user.id
        for user in db.query(User)
        .filter(User.id.in_(friend_ids), User.share_activity.is_(True))
        .all()
        if user.id != me.id
    ]
    if not sharers:
        return {"items": []}
    rows = (
        db.query(Like, User, Company)
        .join(User, User.id == Like.user_id)
        .join(Company, Company.ticker == Like.ticker)
        .filter(Like.user_id.in_(sharers))
        .filter(User.share_activity.is_(True))
        .filter(Like.user_id != me.id)
        .order_by(Like.created_at.desc(), Like.ticker.asc())
        .limit(limit)
        .all()
    )
    items = []
    for like, actor, company in rows:
        price, percent, _available = _shown_quote(company)
        items.append(
            {
                "id": f"{actor.id}:{company.ticker}",
                "actor_user_id": actor.id,
                "actor_handle": actor.handle or "",
                "actor_display_name": actor.display_name or actor.handle or "",
                "kind": "liked_stock",
                "ticker": company.ticker,
                "company_name": company.company_name,
                "short_name": _short_name(company),
                "logo_url": _logo(company),
                "current_price": price,
                "price_change_percent": percent,
                "created_at": _iso(like.created_at),
            }
        )
    return {"items": items}


def share_stock(db: Session, ticker: str) -> dict:
    symbol = (ticker or "").strip().upper()
    company = db.get(Company, symbol) if symbol else None
    if company is None or company.status != "active":
        raise HTTPException(status_code=404, detail=COMPANY_NOT_FOUND)
    price, percent, available = _shown_quote(company)
    description = (company.short_description or "").strip() or None
    return {
        "ticker": company.ticker,
        "company_name": company.company_name,
        "short_name": _short_name(company),
        "logo_url": _logo(company),
        "short_description": description,
        "current_price": price,
        "price_change_percent": percent,
        "price_available": available,
        "interest": _primary_interest(db, company.ticker),
        "is_curated": company_is_curated(company),
        "share_url_path": f"/?stock={company.ticker}",
    }


def list_messages(
    db: Session,
    me: User,
    *,
    with_user_id: str | None,
    limit: int,
) -> dict:
    peer_id = _clean(with_user_id)
    if peer_id is None:
        return {"threads": _threads(db, me)}
    peer = db.get(User, peer_id)
    if peer is None:
        raise HTTPException(status_code=404, detail=PERSON_NOT_FOUND)
    _require_accepted(db, me.id, peer.id)
    now = utcnow()
    (
        db.query(DirectMessage)
        .filter(
            DirectMessage.sender_id == peer.id,
            DirectMessage.recipient_id == me.id,
            DirectMessage.read_at.is_(None),
        )
        .update({DirectMessage.read_at: now}, synchronize_session=False)
    )
    db.commit()
    rows = (
        db.query(DirectMessage)
        .filter(
            or_(
                and_(DirectMessage.sender_id == me.id, DirectMessage.recipient_id == peer.id),
                and_(DirectMessage.sender_id == peer.id, DirectMessage.recipient_id == me.id),
            )
        )
        .order_by(DirectMessage.created_at.desc(), DirectMessage.id.desc())
        .limit(limit)
        .all()
    )
    rows.reverse()
    users = {me.id: me, peer.id: peer}
    return {"messages": [_message_dict(db, row, users) for row in rows]}


def send_message(
    db: Session,
    me: User,
    *,
    recipient_user_id: str | None,
    recipient_handle: str | None,
    body: str | None,
    ticker: str | None,
) -> dict:
    if _clean(recipient_user_id) is None and _clean(recipient_handle) is None:
        raise HTTPException(status_code=400, detail=RECIPIENT_REQUIRED)
    recipient = _resolve_person(
        db,
        handle=recipient_handle,
        user_id=recipient_user_id,
        missing_detail=RECIPIENT_REQUIRED,
    )
    if recipient.id == me.id:
        raise HTTPException(status_code=403, detail=NOT_A_FRIEND)
    _require_accepted(db, me.id, recipient.id)
    text = _clean_body(body)
    symbol, company = _clean_ticker(db, ticker)
    if text is None and symbol is None:
        raise HTTPException(status_code=400, detail=MESSAGE_REQUIRED)
    row = DirectMessage(
        sender_id=me.id,
        recipient_id=recipient.id,
        body=text,
        ticker=symbol,
        created_at=utcnow(),
        read_at=None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"message": _message_dict(db, row, {me.id: me, recipient.id: recipient}, company)}


def _issue_session(db: Session, user: User) -> dict:
    token, token_hash = new_session_token()
    db.add(UserSession(user_id=user.id, token_hash=token_hash, created_at=utcnow()))
    _commit(db, SERVER_ERROR)
    return {"session_token": token, "profile": profile_dict(user)}


def _commit(db: Session, conflict_detail: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        message = str(exc).lower()
        if "token_hash" in message or "user_sessions" in message:
            raise HTTPException(status_code=500, detail=SERVER_ERROR) from None
        raise HTTPException(status_code=409, detail=conflict_detail) from None


def _bearer_token(authorization: str | None) -> str | None:
    if not isinstance(authorization, str) or not authorization.strip():
        return None
    scheme, _, rest = authorization.strip().partition(" ")
    if scheme.lower() != "bearer":
        return None
    token = rest.strip()
    return token or None


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None


def _claimed(user: User | None) -> bool:
    return user is not None and bool((user.handle or "").strip())


def _resolve_person(
    db: Session,
    *,
    handle: str | None,
    user_id: str | None,
    missing_detail: str,
) -> User:
    identity = _clean(user_id)
    handle_text = _clean(handle)
    if identity is None and handle_text is None:
        raise HTTPException(status_code=400, detail=missing_detail)
    if identity is not None:
        user = db.get(User, identity)
        if not _claimed(user):
            raise HTTPException(status_code=404, detail=PERSON_NOT_FOUND)
        if handle_text is not None:
            canonical = canonical_handle(handle_text)
            if canonical is None or canonical != user.handle:
                raise HTTPException(status_code=400, detail=BAD_REQUEST)
        return user
    canonical = canonical_handle(handle_text)
    if canonical is None:
        raise HTTPException(status_code=400, detail=INVALID_HANDLE)
    user = db.query(User).filter(User.handle == canonical).one_or_none()
    if not _claimed(user):
        raise HTTPException(status_code=404, detail=PERSON_NOT_FOUND)
    return user


def _pair(db: Session, left_id: str, right_id: str) -> Friendship | None:
    return (
        db.query(Friendship)
        .filter(
            or_(
                and_(Friendship.requester_id == left_id, Friendship.addressee_id == right_id),
                and_(Friendship.requester_id == right_id, Friendship.addressee_id == left_id),
            )
        )
        .order_by(Friendship.id.asc())
        .first()
    )


def _friendships_for(db: Session, me_id: str) -> dict[str, Friendship]:
    rows = (
        db.query(Friendship)
        .filter(or_(Friendship.requester_id == me_id, Friendship.addressee_id == me_id))
        .all()
    )
    found: dict[str, Friendship] = {}
    for row in rows:
        other = row.addressee_id if row.requester_id == me_id else row.requester_id
        found[other] = row
    return found


def _status_name(row: Friendship | None, me_id: str) -> str:
    if row is None:
        return "none"
    if row.status == _ACCEPTED:
        return "friends"
    if row.requester_id == me_id:
        return "pending_outgoing"
    return "pending_incoming"


def _accepted_ids(db: Session, me_id: str) -> list[str]:
    rows = (
        db.query(Friendship)
        .filter(
            Friendship.status == _ACCEPTED,
            or_(Friendship.requester_id == me_id, Friendship.addressee_id == me_id),
        )
        .all()
    )
    found: list[str] = []
    for row in rows:
        other = row.addressee_id if row.requester_id == me_id else row.requester_id
        if other != me_id and other not in found:
            found.append(other)
    return found


def _require_accepted(db: Session, me_id: str, other_id: str) -> Friendship:
    row = _pair(db, me_id, other_id)
    if row is None or row.status != _ACCEPTED:
        raise HTTPException(status_code=403, detail=NOT_A_FRIEND)
    return row


def _incoming_pending(
    db: Session,
    me: User,
    *,
    request_id: int | None,
    handle: str | None,
) -> tuple[Friendship, User]:
    handle_text = _clean(handle)
    if request_id is None and handle_text is None:
        raise HTTPException(status_code=400, detail=FRIEND_RESOLVE_REQUIRED)
    if request_id is not None:
        row = db.get(Friendship, request_id)
        if row is None or row.addressee_id != me.id or row.status != _PENDING:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        other = db.get(User, row.requester_id)
        if not _claimed(other):
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        if handle_text is not None:
            canonical = canonical_handle(handle_text)
            if canonical is None or canonical != other.handle:
                raise HTTPException(status_code=400, detail=BAD_REQUEST)
        return row, other
    canonical = canonical_handle(handle_text)
    if canonical is None:
        raise HTTPException(status_code=400, detail=INVALID_HANDLE)
    other = db.query(User).filter(User.handle == canonical).one_or_none()
    if not _claimed(other):
        raise HTTPException(status_code=404, detail=PERSON_NOT_FOUND)
    row = (
        db.query(Friendship)
        .filter(
            Friendship.requester_id == other.id,
            Friendship.addressee_id == me.id,
            Friendship.status == _PENDING,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row, other


def _friendship_to_remove(
    db: Session,
    me: User,
    *,
    request_id: int | None,
    handle: str | None,
) -> Friendship:
    handle_text = _clean(handle)
    if request_id is None and handle_text is None:
        raise HTTPException(status_code=400, detail=FRIEND_RESOLVE_REQUIRED)
    if request_id is not None:
        row = db.get(Friendship, request_id)
        if row is None or me.id not in (row.requester_id, row.addressee_id):
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        if row.status not in (_PENDING, _ACCEPTED):
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        other_id = row.addressee_id if row.requester_id == me.id else row.requester_id
        other = db.get(User, other_id)
        if handle_text is not None:
            canonical = canonical_handle(handle_text)
            if other is None or canonical is None or canonical != (other.handle or ""):
                raise HTTPException(status_code=400, detail=BAD_REQUEST)
        return row
    canonical = canonical_handle(handle_text)
    if canonical is None:
        raise HTTPException(status_code=400, detail=INVALID_HANDLE)
    other = db.query(User).filter(User.handle == canonical).one_or_none()
    if not _claimed(other):
        raise HTTPException(status_code=404, detail=PERSON_NOT_FOUND)
    row = _pair(db, me.id, other.id)
    if row is None or row.status not in (_PENDING, _ACCEPTED):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row


def _friendship_out(row: Friendship, other: User, direction: str) -> dict:
    return {
        "request_id": row.id,
        "id": row.id,
        "status": row.status,
        "user_id": other.id,
        "handle": other.handle or "",
        "display_name": other.display_name or other.handle or "",
        "direction": direction,
        "created_at": _iso(row.created_at),
    }


def _friend_entry(row: Friendship, other: User, *, accepted: bool) -> dict:
    moment = row.updated_at if accepted else row.created_at
    if moment is None:
        moment = row.created_at or row.updated_at
    return {
        "request_id": row.id,
        "user_id": other.id,
        "handle": other.handle or "",
        "display_name": other.display_name or other.handle or "",
        "share_activity": bool(other.share_activity),
        "since": _iso(moment),
    }


def _users_by_id(db: Session, ids: list[str]) -> dict[str, User]:
    if not ids:
        return {}
    return {user.id: user for user in db.query(User).filter(User.id.in_(ids)).all()}


def _threads(db: Session, me: User) -> list[dict]:
    friend_ids = _accepted_ids(db, me.id)
    if not friend_ids:
        return []
    peers = [user for user in db.query(User).filter(User.id.in_(friend_ids)).all() if user.id != me.id]
    messages = (
        db.query(DirectMessage)
        .filter(
            or_(
                and_(DirectMessage.sender_id == me.id, DirectMessage.recipient_id.in_(friend_ids)),
                and_(DirectMessage.recipient_id == me.id, DirectMessage.sender_id.in_(friend_ids)),
            )
        )
        .all()
    )
    by_peer: dict[str, list[DirectMessage]] = {peer.id: [] for peer in peers}
    users = {me.id: me, **{peer.id: peer for peer in peers}}
    for message in messages:
        other = message.recipient_id if message.sender_id == me.id else message.sender_id
        if other in by_peer:
            by_peer[other].append(message)
    threads = []
    for peer in peers:
        bucket = by_peer.get(peer.id) or []
        bucket.sort(key=lambda row: (_iso(row.created_at), row.id))
        last = bucket[-1] if bucket else None
        unread = sum(
            1
            for row in bucket
            if row.sender_id == peer.id and row.recipient_id == me.id and row.read_at is None
        )
        threads.append(
            {
                "peer_user_id": peer.id,
                "peer_handle": peer.handle,
                "peer_display_name": peer.display_name or peer.handle,
                "last_message": None if last is None else _message_dict(db, last, users),
                "unread_count": unread,
            }
        )
    threads.sort(key=lambda item: (item["peer_handle"] or "").lower())
    threads.sort(
        key=lambda item: item["last_message"]["created_at"] if item["last_message"] else "",
        reverse=True,
    )
    return threads


def _message_dict(
    db: Session,
    row: DirectMessage,
    users: dict[str, User],
    company: Company | None = None,
) -> dict:
    sender = users.get(row.sender_id)
    if sender is None:
        sender = db.get(User, row.sender_id)
    recipient = users.get(row.recipient_id)
    if recipient is None:
        recipient = db.get(User, row.recipient_id)
    preview = None
    if row.ticker:
        if company is None or company.ticker != row.ticker:
            company = db.get(Company, row.ticker)
        if company is not None:
            preview = _stock_preview(company)
    return {
        "id": row.id,
        "sender_user_id": row.sender_id,
        "sender_handle": None if sender is None else sender.handle,
        "recipient_user_id": row.recipient_id,
        "recipient_handle": None if recipient is None else recipient.handle,
        "body": row.body,
        "ticker": row.ticker,
        "stock_preview": preview,
        "created_at": _iso(row.created_at),
        "read_at": row.read_at.isoformat() if row.read_at is not None else None,
    }


def _clean_body(body: str | None) -> str | None:
    if body is None:
        return None
    if not isinstance(body, str):
        raise HTTPException(status_code=400, detail=BAD_REQUEST)
    text = body.strip()
    if not text:
        return None
    if len(text) > _MESSAGE_MAX:
        raise HTTPException(status_code=400, detail=MESSAGE_TOO_LONG)
    return text


def _clean_ticker(db: Session, ticker: str | None) -> tuple[str | None, Company | None]:
    if ticker is None:
        return None, None
    if not isinstance(ticker, str):
        raise HTTPException(status_code=400, detail=BAD_REQUEST)
    symbol = ticker.strip().upper()
    if not symbol:
        return None, None
    company = db.get(Company, symbol)
    if company is None or company.status != "active":
        raise HTTPException(status_code=404, detail=COMPANY_NOT_FOUND)
    return company.ticker, company


def _stock_preview(company: Company) -> dict:
    price, percent, _available = _shown_quote(company)
    return {
        "ticker": company.ticker,
        "company_name": company.company_name,
        "short_name": _short_name(company),
        "logo_url": _logo(company),
        "current_price": price,
        "price_change_percent": percent,
    }


def _shown_quote(company: Company) -> tuple[float | None, float | None, bool]:
    from app.services.updates import price_for_display

    if price_for_display(company) is None:
        return None, None, False
    return float(company.current_price), float(company.price_change_percent), True


def _short_name(company: Company) -> str | None:
    text = (company.short_name or "").strip()
    return text or None


def _logo(company: Company) -> str | None:
    text = (company.logo_url or "").strip()
    return text or None


def _primary_interest(db: Session, ticker: str) -> str | None:
    rows = db.query(CompanyInterest).filter(CompanyInterest.ticker == ticker).all()
    if not rows:
        return None
    order = {name: index for index, name in enumerate(ALLOWED_INTERESTS)}
    rows.sort(key=lambda row: (order.get(row.interest, 99), row.interest))
    return rows[0].interest


def _like_pattern(needle: str) -> str:
    escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _iso(moment) -> str:
    if moment is None:
        return ""
    return moment.isoformat()
