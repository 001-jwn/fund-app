"""Milestone 8 social accounts, friends, feed, share cards, and messages.

No network. Passwords and session tokens stay out of the database and logs.
"""

from __future__ import annotations

import hashlib
import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

PASSWORD = "s3cure-pass"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _onboard(client, interests=("gaming",)) -> str:
    response = client.post("/onboarding", json={"interests": list(interests)})
    assert response.status_code == 200, response.text
    return response.json()["user_id"]


def _register(client, handle, password=PASSWORD, **extra):
    payload = {"handle": handle, "password": password, **extra}
    response = client.post("/social/register", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"session_token", "profile"}
    assert set(body["profile"]) == {
        "user_id",
        "handle",
        "display_name",
        "share_activity",
        "created_at",
    }
    return body["session_token"], body["profile"]


def _login(client, handle, password=PASSWORD):
    response = client.post("/social/login", json={"handle": handle, "password": password})
    assert response.status_code == 200, response.text
    body = response.json()
    return body["session_token"], body["profile"]


def _error(response, status: int, detail: str) -> None:
    assert response.status_code == status, response.text
    body = response.json()
    assert body["detail"] == detail
    if status == 404:
        assert body["code"] == "not_found"
    else:
        assert body["code"] == "bad_request"


def _database_blob() -> bytes:
    from app import db as dbmod

    path = Path(dbmod.ENGINE.url.database)
    blob = path.read_bytes()
    wal = Path(str(path) + "-wal")
    if wal.exists():
        blob += wal.read_bytes()
    return blob


def _like(client, user_id: str, ticker: str) -> None:
    response = client.post("/like", json={"user_id": user_id, "ticker": ticker})
    assert response.status_code == 200, response.text


def test_register_login_logout_profile_and_in_place_upgrade(client, caplog):
    caplog.set_level(logging.DEBUG)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    for handle, password in (
        ("ab", PASSWORD),
        ("bad handle", PASSWORD),
        ("has-dash", PASSWORD),
        ("a" * 25, PASSWORD),
        ("", PASSWORD),
        ("@@@", PASSWORD),
        ("  @ab  ", PASSWORD),
    ):
        invalid = client.post("/social/register", json={"handle": handle, "password": password})
        _error(
            invalid,
            400,
            "Use 3 to 24 letters, numbers, or underscores for your handle.",
        )

    short = client.post("/social/register", json={"handle": "ada", "password": "12345"})
    _error(short, 400, "Use at least 6 characters for your password.")

    missing_user = client.post(
        "/social/register",
        json={"handle": "ada", "password": PASSWORD, "user_id": "nobody"},
    )
    assert missing_user.status_code == 404

    user_id = _onboard(client)
    _like(client, user_id, "NVDA")
    from app.db import SessionLocal, utcnow
    from app.models import Alert, Like, Match, NotificationPreference, User, UserInterest, UserSession

    session = SessionLocal()
    created_before = session.get(User, user_id).created_at
    session.add(
        Alert(
            user_id=user_id,
            ticker="NVDA",
            kind="move",
            dedupe_key="m8-keep",
            facts="{}",
            line="NVIDIA moved.",
            created_at=utcnow(),
            seen=False,
        )
    )
    session.add(NotificationPreference(user_id=user_id, expo_push_token="ExponentPushToken[keep]"))
    session.commit()
    session.close()

    token, profile = _register(
        client,
        "  @Ada_Lovelace ",
        display_name="  Ada Lovelace  ",
        user_id=user_id,
    )
    assert profile["user_id"] == user_id
    assert profile["handle"] == "ada_lovelace"
    assert profile["display_name"] == "Ada Lovelace"
    assert profile["share_activity"] is False
    me = client.get("/social/me", headers=_auth(token))
    assert me.status_code == 200
    assert me.json() == profile
    assert PASSWORD not in me.text
    assert "password_hash" not in me.text
    assert "ExponentPushToken" not in me.text

    session = SessionLocal()
    try:
        user = session.get(User, user_id)
        assert user.handle == "ada_lovelace"
        assert user.created_at == created_before
        assert PASSWORD not in (user.password_hash or "")
        assert user.password_hash.startswith("scrypt$")
        stored = session.query(UserSession).filter(UserSession.user_id == user_id).one()
        assert stored.token_hash == hashlib.sha256(token.encode("utf-8")).hexdigest()
        assert token not in stored.token_hash
        assert session.get(Like, (user_id, "NVDA")) is not None
        assert session.get(Match, (user_id, "NVDA")) is not None
        assert [row.interest for row in session.query(UserInterest).filter_by(user_id=user_id)] == [
            "gaming"
        ]
        alert = session.query(Alert).filter_by(user_id=user_id, dedupe_key="m8-keep").one()
        assert alert.line == "NVIDIA moved."
        prefs = session.get(NotificationPreference, user_id)
        assert prefs.expo_push_token == "ExponentPushToken[keep]"
        assert session.query(User).filter(User.id == user_id).count() == 1
    finally:
        session.close()

    matches = client.get("/matches", params={"user_id": user_id})
    assert matches.status_code == 200
    assert any(item["ticker"] == "NVDA" for item in matches.json()["matches"])

    blob = _database_blob()
    assert PASSWORD.encode() not in blob
    assert token.encode() not in blob
    assert PASSWORD not in caplog.text
    assert token not in caplog.text

    claimed = client.post(
        "/social/register",
        json={"handle": "ada2", "password": PASSWORD, "user_id": user_id},
    )
    _error(claimed, 409, "Account already claimed")
    taken = client.post("/social/register", json={"handle": "@ADA_LOVELACE", "password": PASSWORD})
    _error(taken, 409, "Handle already taken")

    fresh_token, fresh_profile = _register(client, "fresh_user", display_name="   ")
    assert fresh_profile["user_id"] != user_id
    assert fresh_profile["handle"] == "fresh_user"
    assert fresh_profile["display_name"] == "fresh_user"
    assert fresh_profile["share_activity"] is False

    bad_password = client.post(
        "/social/login",
        json={"handle": "ada_lovelace", "password": "wrong-password"},
    )
    bad_handle = client.post(
        "/social/login",
        json={"handle": "not_a_person", "password": "wrong-password"},
    )
    _error(bad_password, 401, "Please sign in to continue.")
    assert bad_handle.status_code == 401
    assert bad_handle.json() == bad_password.json()
    assert "wrong-password" not in bad_password.text

    logged, logged_profile = _login(client, "@Ada_Lovelace")
    assert logged != token
    assert logged_profile["user_id"] == user_id
    assert client.get("/social/me", headers=_auth(logged)).status_code == 200
    assert client.get("/social/me", headers=_auth(token)).status_code == 200

    logged_out = client.post("/social/logout", headers=_auth(logged))
    assert logged_out.status_code == 200
    assert logged_out.json() == {"ok": True}
    assert token not in logged_out.text
    revoked = client.get("/social/me", headers=_auth(logged))
    _error(revoked, 401, "Please sign in to continue.")
    assert client.get("/social/me", headers=_auth(token)).status_code == 200
    assert client.get("/social/me").status_code == 401
    assert client.get("/social/me", headers={"Authorization": "Bearer"}).status_code == 401
    assert client.get("/social/me", headers={"Authorization": "Basic abc"}).status_code == 401

    renamed = client.put(
        "/social/me",
        headers=_auth(token),
        json={"display_name": "Ada", "share_activity": True},
    )
    assert renamed.status_code == 200
    assert renamed.json()["display_name"] == "Ada"
    assert renamed.json()["share_activity"] is True
    assert renamed.json()["handle"] == "ada_lovelace"
    hidden = client.put("/social/me", headers=_auth(token), json={"share_activity": False})
    assert hidden.status_code == 200
    assert hidden.json()["display_name"] == "Ada"
    assert hidden.json()["share_activity"] is False
    reset = client.put("/social/me", headers=_auth(token), json={"display_name": "   "})
    assert reset.status_code == 200
    assert reset.json()["display_name"] == "ada_lovelace"
    assert reset.json()["share_activity"] is False
    assert client.post("/social/logout", headers=_auth(fresh_token)).status_code == 200
    assert "s3cure-pass" not in caplog.text


def test_password_hash_falls_back_to_pbkdf2_without_scrypt(monkeypatch):
    from app.services import passwords

    monkeypatch.setattr(passwords.hashlib, "scrypt", None)
    stored = passwords.hash_password(PASSWORD)
    assert stored.startswith("pbkdf2$sha256$")
    assert PASSWORD not in stored
    assert passwords.verify_password(PASSWORD, stored) is True
    assert passwords.verify_password("other-password", stored) is False
    assert passwords.verify_password(PASSWORD, "not-a-hash") is False
    source = Path(passwords.__file__).read_text(encoding="utf-8")
    assert "compare_digest" in source
    assert "scrypt" in source
    assert "pbkdf2_hmac" in source


def test_search_friendship_status_and_friend_lifecycle(client):
    ada, ada_profile = _register(client, "ada", display_name="Ada Lovelace")
    bea, bea_profile = _register(client, "bea", display_name="Bea Stone")
    cam, cam_profile = _register(client, "cam", display_name="Cam Zq")

    empty = client.get("/users/search", headers=_auth(ada))
    assert empty.status_code == 200
    assert empty.json() == {"users": []}
    for query in ("", "   ", "@@@", "@"):
        blank = client.get("/users/search", headers=_auth(ada), params={"q": query})
        assert blank.status_code == 200
        assert blank.json() == {"users": []}

    found = client.get("/users/search", headers=_auth(ada), params={"q": "@BEA"})
    assert found.status_code == 200
    hits = found.json()["users"]
    assert [hit["handle"] for hit in hits] == ["bea"]
    assert hits[0]["friendship_status"] == "none"
    assert set(hits[0]) == {"user_id", "handle", "display_name", "friendship_status"}
    by_name = client.get("/users/search", headers=_auth(bea), params={"q": "lovelace"})
    assert [hit["handle"] for hit in by_name.json()["users"]] == ["ada"]
    assert ada_profile["user_id"] not in {hit["user_id"] for hit in client.get("/users/search", headers=_auth(ada), params={"q": "ada"}).json()["users"]}

    missing = client.post("/friends/request", headers=_auth(ada), json={})
    _error(missing, 400, "Enter a handle or choose someone to add.")
    self_handle = client.post("/friends/request", headers=_auth(ada), json={"handle": "@Ada"})
    _error(self_handle, 400, "You can't add yourself.")
    self_id = client.post(
        "/friends/request",
        headers=_auth(ada),
        json={"target_user_id": ada_profile["user_id"]},
    )
    _error(self_id, 400, "You can't add yourself.")
    unknown = client.post("/friends/request", headers=_auth(ada), json={"handle": "nobody"})
    _error(unknown, 404, "We couldn't find that person.")

    requested = client.post("/friends/request", headers=_auth(ada), json={"handle": "@Bea"})
    assert requested.status_code == 200, requested.text
    friendship = requested.json()["friendship"]
    assert requested.json()["ok"] is True
    assert friendship["status"] == "pending"
    assert friendship["direction"] == "outgoing"
    assert friendship["request_id"] == friendship["id"]
    assert friendship["user_id"] == bea_profile["user_id"]
    assert friendship["handle"] == "bea"
    request_id = friendship["request_id"]

    again = client.post("/friends/request", headers=_auth(ada), json={"target_user_id": bea_profile["user_id"]})
    _error(again, 409, "That friend request is already pending.")

    ada_hits = client.get("/users/search", headers=_auth(ada), params={"q": "bea"}).json()["users"]
    bea_hits = client.get("/users/search", headers=_auth(bea), params={"q": "ada"}).json()["users"]
    assert ada_hits[0]["friendship_status"] == "pending_outgoing"
    assert bea_hits[0]["friendship_status"] == "pending_incoming"

    lists = client.get("/friends", headers=_auth(ada)).json()
    assert [item["handle"] for item in lists["outgoing_requests"]] == ["bea"]
    assert lists["incoming_requests"] == []
    assert lists["friends"] == []
    assert lists["outgoing_requests"][0]["share_activity"] is False
    assert set(lists["outgoing_requests"][0]) == {
        "request_id",
        "user_id",
        "handle",
        "display_name",
        "share_activity",
        "since",
    }
    incoming = client.get("/friends", headers=_auth(bea)).json()["incoming_requests"]
    assert [item["handle"] for item in incoming] == ["ada"]

    not_mine = client.post("/friends/accept", headers=_auth(ada), json={"request_id": request_id})
    _error(not_mine, 404, "We couldn't find that. Please try again.")
    accepted = client.post("/friends/accept", headers=_auth(bea), json={"handle": "ada"})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["friendship"]["status"] == "accepted"
    assert accepted.json()["friendship"]["direction"] == "incoming"
    assert client.get("/users/search", headers=_auth(ada), params={"q": "bea"}).json()["users"][0][
        "friendship_status"
    ] == "friends"

    duplicate = client.post("/friends/request", headers=_auth(ada), json={"handle": "bea"})
    _error(duplicate, 409, "You're already friends.")

    client.put("/social/me", headers=_auth(bea), json={"share_activity": True})
    friends = client.get("/friends", headers=_auth(ada)).json()
    assert [item["handle"] for item in friends["friends"]] == ["bea"]
    assert friends["friends"][0]["share_activity"] is True
    assert friends["incoming_requests"] == []
    assert friends["outgoing_requests"] == []

    unfriend = client.post("/friends/decline", headers=_auth(ada), json={"handle": "@Bea"})
    assert unfriend.status_code == 200
    assert unfriend.json() == {"ok": True}
    assert client.get("/friends", headers=_auth(ada)).json()["friends"] == []
    assert client.get("/users/search", headers=_auth(ada), params={"q": "bea"}).json()["users"][0][
        "friendship_status"
    ] == "none"

    # A new outgoing request can be declined by the recipient, then sent again.
    client.post("/friends/request", headers=_auth(ada), json={"handle": "bea"})
    incoming_id = client.get("/friends", headers=_auth(bea)).json()["incoming_requests"][0]["request_id"]
    declined = client.post("/friends/decline", headers=_auth(bea), json={"request_id": incoming_id})
    assert declined.status_code == 200
    assert client.get("/friends", headers=_auth(ada)).json()["outgoing_requests"] == []

    # An incoming pending request is accepted when the recipient requests back.
    client.post("/friends/request", headers=_auth(cam), json={"handle": "ada"})
    from app.db import SessionLocal
    from app.models import Friendship

    auto = client.post(
        "/friends/request",
        headers=_auth(ada),
        json={"target_user_id": cam_profile["user_id"]},
    )
    assert auto.status_code == 200, auto.text
    assert auto.json()["friendship"]["status"] == "accepted"
    assert auto.json()["friendship"]["direction"] == "incoming"
    assert auto.json()["friendship"]["handle"] == "cam"
    session = SessionLocal()
    try:
        pair = [
            row
            for row in session.query(Friendship).all()
            if {row.requester_id, row.addressee_id} == {ada_profile["user_id"], cam_profile["user_id"]}
        ]
        assert len(pair) == 1
        assert pair[0].status == "accepted"
    finally:
        session.close()
    assert client.get("/users/search", headers=_auth(cam), params={"q": "ada"}).json()["users"][0][
        "friendship_status"
    ] == "friends"


def test_user_search_limit_escape_and_claimed_only(client):
    token, me = _register(client, "seeker", display_name="Seeker")
    from app.db import SessionLocal, utcnow
    from app.models import User

    session = SessionLocal()
    session.add(
        User(
            id="hidden-anon",
            created_at=utcnow(),
            handle=None,
            display_name="zq hidden",
            share_activity=False,
        )
    )
    session.add(
        User(
            id="score-under",
            created_at=utcnow(),
            handle="zq_under",
            display_name="Under",
            password_hash="scrypt$unused",
            share_activity=False,
        )
    )
    session.add(
        User(
            id="score-x",
            created_at=utcnow(),
            handle="zqxu",
            display_name="No underscore",
            password_hash="scrypt$unused",
            share_activity=False,
        )
    )
    for number in range(21):
        session.add(
            User(
                id=f"zq-{number}",
                created_at=utcnow(),
                handle=f"zq{number:02d}",
                display_name=f"Zq {number}",
                password_hash="scrypt$unused",
                share_activity=False,
            )
        )
    session.commit()
    session.close()

    limited = client.get("/users/search", headers=_auth(token), params={"q": "zq"})
    assert limited.status_code == 200
    handles = [hit["handle"] for hit in limited.json()["users"]]
    assert len(handles) == 20
    assert me["handle"] not in handles
    assert "zq hidden" not in {hit["display_name"] for hit in limited.json()["users"]}
    assert all(hit["friendship_status"] == "none" for hit in limited.json()["users"])

    underscore = client.get("/users/search", headers=_auth(token), params={"q": "q_u"})
    assert [hit["handle"] for hit in underscore.json()["users"]] == ["zq_under"]


def test_opt_in_activity_feed_hides_everyone_except_sharing_friends(client):
    viewer_id = _onboard(client)
    friend_id = _onboard(client)
    stranger_id = _onboard(client)
    pending_id = _onboard(client)
    _like(client, viewer_id, "NVDA")
    _like(client, friend_id, "NVDA")
    _like(client, friend_id, "AMD")
    _like(client, stranger_id, "NVDA")
    _like(client, pending_id, "AMD")

    viewer, viewer_profile = _register(client, "viewer", user_id=viewer_id)
    friend, friend_profile = _register(client, "friend", user_id=friend_id)
    stranger, stranger_profile = _register(client, "stranger", user_id=stranger_id)
    pending, pending_profile = _register(client, "pending", user_id=pending_id)

    from app.db import SessionLocal
    from app.models import Company, Like

    session = SessionLocal()
    session.get(Like, (friend_id, "NVDA")).created_at = datetime(2026, 6, 1, 15, 0, 0)
    session.get(Like, (friend_id, "AMD")).created_at = datetime(2026, 6, 2, 15, 0, 0)
    amd = session.get(Company, "AMD")
    amd.current_price = 120.5
    amd.price_change_percent = 1.25
    amd.latest_quote_at = datetime(2026, 6, 2, 15, 0, 0)
    amd.logo_url = "https://example.com/amd.png"
    session.commit()
    session.close()

    asked = client.post("/friends/request", headers=_auth(viewer), json={"handle": "friend"})
    assert asked.status_code == 200
    accepted = client.post("/friends/accept", headers=_auth(friend), json={"handle": "viewer"})
    assert accepted.status_code == 200
    pending_request = client.post(
        "/friends/request",
        headers=_auth(viewer),
        json={"target_user_id": pending_profile["user_id"]},
    )
    assert pending_request.status_code == 200
    for token in (stranger, pending, viewer):
        turned_on = client.put("/social/me", headers=_auth(token), json={"share_activity": True})
        assert turned_on.status_code == 200

    hidden = client.get("/social/feed", headers=_auth(viewer))
    assert hidden.status_code == 200
    assert hidden.json() == {"items": []}

    shown = client.put("/social/me", headers=_auth(friend), json={"share_activity": True})
    assert shown.json()["share_activity"] is True
    feed = client.get("/social/feed", headers=_auth(viewer), params={"limit": "100"})
    assert feed.status_code == 200
    items = feed.json()["items"]
    assert [item["ticker"] for item in items] == ["AMD", "NVDA"]
    assert {item["actor_user_id"] for item in items} == {friend_profile["user_id"]}
    assert viewer_profile["user_id"] not in {item["actor_user_id"] for item in items}
    assert stranger_profile["user_id"] not in {item["actor_user_id"] for item in items}
    assert pending_profile["user_id"] not in {item["actor_user_id"] for item in items}
    top = items[0]
    assert top["kind"] == "liked_stock"
    assert top["id"] == f"{friend_id}:AMD"
    assert top["actor_handle"] == "friend"
    assert top["company_name"] == "Advanced Micro Devices, Inc."
    assert top["short_name"] == "AMD"
    assert top["logo_url"] == "https://example.com/amd.png"
    assert top["current_price"] == 120.5
    assert top["price_change_percent"] == 1.25
    assert top["created_at"]

    only_newest = client.get("/social/feed", headers=_auth(viewer), params={"limit": "0"})
    assert [item["ticker"] for item in only_newest.json()["items"]] == ["AMD"]
    junk = client.get("/social/feed", headers=_auth(viewer), params={"limit": "nope"})
    _error(junk, 422, "That didn't work. Please try again.")

    client.put("/social/me", headers=_auth(friend), json={"share_activity": False})
    assert client.get("/social/feed", headers=_auth(viewer)).json() == {"items": []}
    # A stranger who shares, and the viewer themself, still do not fill the feed.
    stranger_feed = client.get("/social/feed", headers=_auth(stranger))
    assert all(item["actor_user_id"] != viewer_profile["user_id"] for item in stranger_feed.json()["items"])
    assert stranger_feed.json()["items"] == []


def test_public_stock_share_card_needs_no_auth(client):
    hidden = client.get("/social/share/stock/nvda")
    assert hidden.status_code == 200, hidden.text
    body = hidden.json()
    assert body["ticker"] == "NVDA"
    assert body["company_name"] == "NVIDIA Corporation"
    assert body["short_name"] == "NVIDIA"
    assert body["interest"] == "gaming"
    assert body["is_curated"] is True
    assert body["share_url_path"] == "/?stock=NVDA"
    assert body["price_available"] is False
    assert body["current_price"] is None
    assert body["price_change_percent"] is None
    assert body["short_description"]
    assert set(body) == {
        "ticker",
        "company_name",
        "short_name",
        "logo_url",
        "short_description",
        "current_price",
        "price_change_percent",
        "price_available",
        "interest",
        "is_curated",
        "share_url_path",
    }

    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    nvda = session.get(Company, "NVDA")
    nvda.current_price = 210.5
    nvda.price_change_percent = 1.5
    nvda.latest_quote_at = datetime(2026, 6, 2, 15, 0, 0)
    nvda.logo_url = "https://example.com/nvda.png"
    session.add(
        Company(
            ticker="GONE",
            company_name="Delisted Example",
            status="delisted",
            is_curated=True,
        )
    )
    session.commit()
    session.close()

    priced = client.get(
        "/social/share/stock/NVDA",
        headers={"Authorization": "Bearer not-a-session"},
    )
    assert priced.status_code == 200
    assert priced.json()["price_available"] is True
    assert priced.json()["current_price"] == 210.5
    assert priced.json()["price_change_percent"] == 1.5
    assert priced.json()["logo_url"] == "https://example.com/nvda.png"
    missing = client.get("/social/share/stock/NOPE")
    _error(missing, 404, "We couldn't find that company.")
    inactive = client.get("/social/share/stock/gone")
    _error(inactive, 404, "We couldn't find that company.")


def test_direct_messages_between_accepted_friends(client):
    ada, ada_profile = _register(client, "ada")
    mira, mira_profile = _register(client, "mira")
    anna, anna_profile = _register(client, "anna")
    aaron, _aaron = _register(client, "aaron")
    zoe, _zoe = _register(client, "zoe")
    stranger, stranger_profile = _register(client, "stranger")

    def friend(left_token, right_token, right_handle):
        asked = client.post("/friends/request", headers=_auth(left_token), json={"handle": right_handle})
        assert asked.status_code == 200, asked.text
        if asked.json()["friendship"]["status"] == "accepted":
            return
        accepted = client.post(
            "/friends/accept",
            headers=_auth(right_token),
            json={"request_id": asked.json()["friendship"]["request_id"]},
        )
        assert accepted.status_code == 200, accepted.text

    # Pending is not enough to message.
    client.post("/friends/request", headers=_auth(ada), json={"handle": "mira"})
    too_soon = client.post(
        "/social/messages",
        headers=_auth(ada),
        json={"recipient_handle": "mira", "body": "hello"},
    )
    _error(too_soon, 403, "You can only do that with a friend.")
    client.post("/friends/accept", headers=_auth(mira), json={"handle": "ada"})
    friend(ada, anna, "anna")
    friend(ada, aaron, "aaron")
    friend(ada, zoe, "zoe")

    blocked = client.post(
        "/social/messages",
        headers=_auth(stranger),
        json={"recipient_user_id": ada_profile["user_id"], "body": "hi"},
    )
    _error(blocked, 403, "You can only do that with a friend.")
    missing_person = client.post(
        "/social/messages",
        headers=_auth(ada),
        json={"recipient_user_id": "missing-user", "body": "hi"},
    )
    _error(missing_person, 404, "We couldn't find that person.")
    empty = client.post(
        "/social/messages",
        headers=_auth(ada),
        json={"recipient_handle": "mira", "body": "   ", "ticker": "  "},
    )
    _error(empty, 400, "Write a message or choose a stock to share.")
    neither = client.post("/social/messages", headers=_auth(ada), json={"recipient_handle": "mira"})
    _error(neither, 400, "Write a message or choose a stock to share.")
    too_long = client.post(
        "/social/messages",
        headers=_auth(ada),
        json={"recipient_handle": "@Mira", "body": "a" * 1001},
    )
    _error(too_long, 400, "That message is too long. Keep it under 1000 characters.")
    bad_ticker = client.post(
        "/social/messages",
        headers=_auth(ada),
        json={"recipient_handle": "mira", "ticker": "NOPE"},
    )
    _error(bad_ticker, 404, "We couldn't find that company.")
    closed = client.get(
        "/social/messages",
        headers=_auth(ada),
        params={"with_user_id": stranger_profile["user_id"]},
    )
    _error(closed, 403, "You can only do that with a friend.")
    unknown_thread = client.get(
        "/social/messages",
        headers=_auth(ada),
        params={"with_user_id": "missing-user"},
    )
    _error(unknown_thread, 404, "We couldn't find that person.")

    from app.db import SessionLocal
    from app.models import Company, DirectMessage

    session = SessionLocal()
    nvda = session.get(Company, "NVDA")
    nvda.current_price = 210.5
    nvda.price_change_percent = -0.5
    nvda.latest_quote_at = datetime(2026, 6, 2, 15, 0, 0)
    nvda.logo_url = "https://example.com/nvda.png"
    session.commit()
    session.close()

    text_only = client.post(
        "/social/messages",
        headers=_auth(ada),
        json={"recipient_handle": "@Mira", "body": "  hello mira  "},
    )
    assert text_only.status_code == 200, text_only.text
    first = text_only.json()["message"]
    assert set(first) == {
        "id",
        "sender_user_id",
        "sender_handle",
        "recipient_user_id",
        "recipient_handle",
        "body",
        "ticker",
        "stock_preview",
        "created_at",
        "read_at",
    }
    assert first["body"] == "hello mira"
    assert first["ticker"] is None
    assert first["stock_preview"] is None
    assert first["read_at"] is None
    assert first["sender_user_id"] == ada_profile["user_id"]
    assert first["recipient_handle"] == "mira"

    card_only = client.post(
        "/social/messages",
        headers=_auth(mira),
        json={"recipient_user_id": ada_profile["user_id"], "ticker": "nvda"},
    )
    assert card_only.status_code == 200, card_only.text
    card = card_only.json()["message"]
    assert card["body"] is None
    assert card["ticker"] == "NVDA"
    assert card["stock_preview"]["ticker"] == "NVDA"
    assert card["stock_preview"]["company_name"] == "NVIDIA Corporation"
    assert card["stock_preview"]["short_name"] == "NVIDIA"
    assert card["stock_preview"]["logo_url"] == "https://example.com/nvda.png"
    assert card["stock_preview"]["current_price"] == 210.5
    assert card["stock_preview"]["price_change_percent"] == -0.5

    exact = "b" * 1000
    both = client.post(
        "/social/messages",
        headers=_auth(ada),
        json={"recipient_handle": "mira", "body": f"  {exact}  ", "ticker": "NVDA"},
    )
    assert both.status_code == 200, both.text
    assert both.json()["message"]["body"] == exact
    assert both.json()["message"]["stock_preview"]["ticker"] == "NVDA"

    anna_note = client.post(
        "/social/messages",
        headers=_auth(anna),
        json={"recipient_handle": "ada", "body": "from anna"},
    )
    assert anna_note.status_code == 200

    session = SessionLocal()
    for row, stamp in (
        (session.get(DirectMessage, first["id"]), datetime(2026, 6, 1, 12, 0, 0)),
        (session.get(DirectMessage, card["id"]), datetime(2026, 6, 1, 13, 0, 0)),
        (session.get(DirectMessage, both.json()["message"]["id"]), datetime(2026, 6, 3, 12, 0, 0)),
        (session.get(DirectMessage, anna_note.json()["message"]["id"]), datetime(2026, 6, 2, 12, 0, 0)),
    ):
        row.created_at = stamp
    session.commit()
    session.close()

    threads = client.get("/social/messages", headers=_auth(ada))
    assert threads.status_code == 200
    body = threads.json()
    assert set(body) == {"threads"}
    assert [item["peer_handle"] for item in body["threads"]] == ["mira", "anna", "aaron", "zoe"]
    mira_thread = body["threads"][0]
    anna_thread = body["threads"][1]
    assert mira_thread["unread_count"] == 1
    assert mira_thread["last_message"]["body"] == exact
    assert anna_thread["unread_count"] == 1
    assert anna_thread["last_message"]["body"] == "from anna"
    assert body["threads"][2]["last_message"] is None
    assert body["threads"][2]["unread_count"] == 0
    assert body["threads"][3]["peer_handle"] == "zoe"

    opened = client.get(
        "/social/messages",
        headers=_auth(ada),
        params={"with_user_id": mira_profile["user_id"], "limit": "50"},
    )
    assert opened.status_code == 200
    messages = opened.json()
    assert set(opened.json()) == {"messages"}
    assert [item["id"] for item in messages["messages"]] == [
        first["id"],
        card["id"],
        both.json()["message"]["id"],
    ]
    assert messages["messages"][0]["read_at"] is None
    assert messages["messages"][1]["read_at"]
    assert messages["messages"][2]["read_at"] is None

    reread = client.get("/social/messages", headers=_auth(ada))
    by_handle = {item["peer_handle"]: item for item in reread.json()["threads"]}
    assert by_handle["mira"]["unread_count"] == 0
    assert by_handle["anna"]["unread_count"] == 1

    mira_view = client.get(
        "/social/messages",
        headers=_auth(mira),
        params={"with_user_id": ada_profile["user_id"]},
    )
    mira_messages = mira_view.json()["messages"]
    assert [item["read_at"] is not None for item in mira_messages] == [True, True, True]
    after = client.get("/social/messages", headers=_auth(mira))
    mira_threads = {item["peer_handle"]: item for item in after.json()["threads"]}
    assert mira_threads["ada"]["unread_count"] == 0
    assert anna_profile["user_id"] not in {item["peer_user_id"] for item in after.json()["threads"]}
    assert [item["peer_handle"] for item in after.json()["threads"]] == ["ada"]


def test_existing_sqlite_lifespan_upgrade_preserves_rows_and_health(tmp_path, monkeypatch):
    db_file = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        """
        CREATE TABLE users (
            id VARCHAR(64) NOT NULL PRIMARY KEY,
            created_at DATETIME
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE companies (
            ticker VARCHAR(32) NOT NULL PRIMARY KEY,
            company_name VARCHAR(255) NOT NULL,
            short_name TEXT,
            sub_theme VARCHAR(64),
            short_description TEXT,
            current_price FLOAT,
            price_change_percent FLOAT,
            holder_count INTEGER,
            latest_news_headline TEXT,
            latest_news_summary TEXT,
            latest_news_date VARCHAR(32),
            latest_quote_at DATETIME,
            latest_news_source TEXT,
            latest_news_url TEXT,
            latest_news_id TEXT,
            latest_news_unix FLOAT,
            quarterly_summary TEXT,
            last_quarter_date VARCHAR(32),
            logo_url TEXT,
            status VARCHAR(16),
            data_updated_at DATETIME,
            how_they_make_money TEXT,
            bull_case TEXT,
            bear_case TEXT,
            sparkline_json TEXT,
            sparkline_updated_at DATETIME,
            is_curated BOOLEAN NOT NULL DEFAULT 1
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE user_interests (
            user_id VARCHAR(64) NOT NULL,
            interest VARCHAR(32) NOT NULL,
            PRIMARY KEY (user_id, interest),
            FOREIGN KEY(user_id) REFERENCES users (id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE likes (
            user_id VARCHAR(64) NOT NULL,
            ticker VARCHAR(32) NOT NULL,
            created_at DATETIME,
            liked_price FLOAT,
            PRIMARY KEY (user_id, ticker),
            FOREIGN KEY(user_id) REFERENCES users (id),
            FOREIGN KEY(ticker) REFERENCES companies (ticker)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE matches (
            user_id VARCHAR(64) NOT NULL,
            ticker VARCHAR(32) NOT NULL,
            created_at DATETIME,
            PRIMARY KEY (user_id, ticker),
            FOREIGN KEY(user_id) REFERENCES users (id),
            FOREIGN KEY(ticker) REFERENCES companies (ticker)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE alerts (
            id INTEGER PRIMARY KEY,
            user_id VARCHAR(64) NOT NULL,
            ticker VARCHAR(32) NOT NULL,
            kind VARCHAR(16) NOT NULL,
            dedupe_key TEXT NOT NULL,
            facts TEXT NOT NULL,
            line TEXT NOT NULL,
            created_at DATETIME,
            seen BOOLEAN,
            FOREIGN KEY(user_id) REFERENCES users (id),
            FOREIGN KEY(ticker) REFERENCES companies (ticker)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE notification_preferences (
            user_id VARCHAR(64) PRIMARY KEY,
            expo_push_token TEXT,
            enabled BOOLEAN NOT NULL,
            quiet_hours_start VARCHAR(5) NOT NULL,
            quiet_hours_end VARCHAR(5) NOT NULL,
            timezone VARCHAR(80) NOT NULL,
            alert_big_moves BOOLEAN NOT NULL,
            alert_earnings BOOLEAN NOT NULL,
            alert_sec_filings BOOLEAN NOT NULL,
            updated_at DATETIME,
            FOREIGN KEY(user_id) REFERENCES users (id)
        )
        """
    )
    conn.execute(
        "INSERT INTO users (id, created_at) VALUES ('legacy-user', '2026-01-15 12:00:00')"
    )
    conn.execute(
        """
        INSERT INTO companies (ticker, company_name, status, is_curated, holder_count)
        VALUES ('NVDA', 'OLD NVIDIA', 'active', 1, 7)
        """
    )
    conn.execute(
        "INSERT INTO user_interests (user_id, interest) VALUES ('legacy-user', 'gaming')"
    )
    conn.execute(
        """
        INSERT INTO likes (user_id, ticker, created_at, liked_price)
        VALUES ('legacy-user', 'NVDA', '2026-01-15 12:00:00', 188.25)
        """
    )
    conn.execute(
        """
        INSERT INTO matches (user_id, ticker, created_at)
        VALUES ('legacy-user', 'NVDA', '2026-01-15 12:00:00')
        """
    )
    conn.execute(
        """
        INSERT INTO alerts (
            user_id, ticker, kind, dedupe_key, facts, line, created_at, seen
        ) VALUES (
            'legacy-user', 'NVDA', 'move', 'legacy', '{}', 'Kept alert.',
            '2026-01-15 12:00:00', 0
        )
        """
    )
    conn.execute(
        """
        INSERT INTO notification_preferences (
            user_id, expo_push_token, enabled, quiet_hours_start, quiet_hours_end,
            timezone, alert_big_moves, alert_earnings, alert_sec_filings, updated_at
        ) VALUES (
            'legacy-user', 'ExponentPushToken[legacy]', 0, '22:00', '08:00',
            'America/New_York', 1, 1, 1, '2026-01-15 12:00:00'
        )
        """
    )
    conn.commit()
    conn.close()
    assert "user_sessions" not in _table_names(db_file)

    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + db_file.resolve().as_posix())
    monkeypatch.setenv("FINNHUB_API_KEY", "")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "0")
    monkeypatch.setenv("FUN_D_SPARKLINE_LIVE", "0")
    monkeypatch.setenv("SEC_USER_AGENT", "")
    monkeypatch.setenv("FUND_OFFLINE", "1")
    monkeypatch.delenv("FUND_BACKGROUND_REFRESH", raising=False)
    monkeypatch.delenv("FUND_COLLAB_SIGNALS", raising=False)

    from app.main import create_app

    with TestClient(create_app()) as test_client:
        health = test_client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["database"] == "ok"
        assert health.json()["db_backend"] == "sqlite"

        from app import db as dbmod
        from app.models import Alert, Company, Like, NotificationPreference, User, UserInterest

        dbmod.init_db()
        names = [row[1] for row in sqlite3.connect(db_file).execute("PRAGMA table_info(users)")]
        for column in ("handle", "display_name", "password_hash", "share_activity"):
            assert names.count(column) == 1
        assert "user_sessions" in _table_names(db_file)
        assert "friendships" in _table_names(db_file)
        assert "direct_messages" in _table_names(db_file)

        session = dbmod.SessionLocal()
        try:
            user = session.get(User, "legacy-user")
            assert user is not None
            assert user.handle is None
            assert user.password_hash is None
            assert user.share_activity is False
            assert session.get(Like, ("legacy-user", "NVDA")).liked_price == 188.25
            assert session.get(Company, "NVDA").holder_count == 7
            assert [row.interest for row in session.query(UserInterest).filter_by(user_id="legacy-user")] == [
                "gaming"
            ]
            assert session.query(Alert).filter_by(user_id="legacy-user").one().line == "Kept alert."
            prefs = session.get(NotificationPreference, "legacy-user")
            assert prefs.expo_push_token == "ExponentPushToken[legacy]"
            assert prefs.quiet_hours_start == "22:00"
        finally:
            session.close()
        from sqlalchemy import inspect as sa_inspect

        assert dbmod._handle_already_unique(sa_inspect(dbmod.ENGINE))

        matches = test_client.get("/matches", params={"user_id": "legacy-user"})
        assert matches.status_code == 200
        assert any(item["ticker"] == "NVDA" for item in matches.json()["matches"])

        claimed = test_client.post(
            "/social/register",
            json={"handle": "legacy", "password": PASSWORD, "user_id": "legacy-user"},
        )
        assert claimed.status_code == 200, claimed.text
        assert claimed.json()["profile"]["user_id"] == "legacy-user"
        assert claimed.json()["profile"]["created_at"].startswith("2026-01-15")
        session = dbmod.SessionLocal()
        try:
            assert session.get(Like, ("legacy-user", "NVDA")).liked_price == 188.25
            assert session.query(Alert).filter_by(user_id="legacy-user").count() == 1
        finally:
            session.close()
        assert test_client.get("/health").status_code == 200

        other = test_client.post("/onboarding", json={"interests": ["gaming"]})
        assert other.status_code == 200
        dbmod.init_db()
        names_again = [row[1] for row in sqlite3.connect(db_file).execute("PRAGMA table_info(users)")]
        assert names_again.count("handle") == 1
        assert names_again.count("share_activity") == 1


def test_postgres_social_ddl_matches_sqlite(tmp_path, monkeypatch):
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.dialects.sqlite import dialect as sqlite_dialect
    from sqlalchemy.schema import CreateTable

    from app import db as dbmod
    from app.models import DirectMessage, Friendship, User, UserSession

    assert dbmod._column_ddl("share_activity", "BOOLEAN", "sqlite") == (
        "BOOLEAN NOT NULL DEFAULT 0"
    )
    assert dbmod._column_ddl("share_activity", "BOOLEAN", "postgresql") == (
        "BOOLEAN NOT NULL DEFAULT FALSE"
    )
    for column, column_type in dbmod._MISSING_USER_COLUMNS:
        if column == "share_activity":
            continue
        assert dbmod._column_ddl(column, column_type, "sqlite") == column_type
        assert dbmod._column_ddl(column, column_type, "postgresql") == column_type

    for model in (UserSession, Friendship, DirectMessage):
        pg_sql = str(CreateTable(model.__table__).compile(dialect=postgresql.dialect()))
        lite_sql = str(CreateTable(model.__table__).compile(dialect=sqlite_dialect()))
        for column in model.__table__.columns:
            assert column.name in pg_sql
            assert column.name in lite_sql
        assert "PRAGMA" not in pg_sql
        assert "PRAGMA" not in lite_sql
    for dialect_sql in (
        str(CreateTable(User.__table__).compile(dialect=postgresql.dialect())),
        str(CreateTable(User.__table__).compile(dialect=sqlite_dialect())),
    ):
        for name in ("handle", "display_name", "password_hash", "share_activity"):
            assert name in dialect_sql

    pg = dbmod.make_engine("postgresql://user:placeholder@localhost:5432/fund")
    sqlite_engine = dbmod.make_engine("sqlite:///" + (tmp_path / "mock.db").as_posix())
    try:
        for engine, expected_share in (
            (pg, "ALTER TABLE users ADD COLUMN share_activity BOOLEAN NOT NULL DEFAULT FALSE"),
            (sqlite_engine, "ALTER TABLE users ADD COLUMN share_activity BOOLEAN NOT NULL DEFAULT 0"),
        ):
            executed: list[str] = []

            class Conn:
                def exec_driver_sql(self, sql):
                    executed.append(sql)

            class Begin:
                def __enter__(self):
                    return Conn()

                def __exit__(self, *_args):
                    return False

            class Inspector:
                def __init__(self):
                    self.columns = ["id", "created_at"]
                    self.indexes = []
                    self.uniques = []

                def has_table(self, name):
                    return name == "users"

                def get_columns(self, name):
                    return [{"name": column} for column in self.columns]

                def get_indexes(self, name):
                    return list(self.indexes)

                def get_unique_constraints(self, name):
                    return list(self.uniques)

            inspector = Inspector()
            previous = (dbmod.ENGINE, dbmod.SessionLocal)
            dbmod.ENGINE = engine
            monkeypatch.setattr(engine, "begin", lambda: Begin())
            monkeypatch.setattr(dbmod, "inspect", lambda _engine: inspector)
            try:
                dbmod._add_missing_user_columns()
                assert executed == [
                    "ALTER TABLE users ADD COLUMN handle TEXT",
                    "ALTER TABLE users ADD COLUMN display_name TEXT",
                    "ALTER TABLE users ADD COLUMN password_hash TEXT",
                    expected_share,
                ]
                assert all("PRAGMA" not in sql for sql in executed)
                assert all("placeholder" not in sql for sql in executed)
                executed.clear()
                inspector.columns = ["id", "created_at", "handle", "display_name", "password_hash", "share_activity"]
                dbmod._add_missing_user_columns()
                assert executed == []
                dbmod._ensure_users_handle_unique_index()
                assert executed == [
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_handle ON users (handle)"
                ]
                executed.clear()
                inspector.indexes = [{"unique": True, "column_names": ["handle"]}]
                dbmod._ensure_users_handle_unique_index()
                assert executed == []
            finally:
                dbmod.ENGINE, dbmod.SessionLocal = previous
    finally:
        pg.dispose()
        sqlite_engine.dispose()


def test_social_code_does_not_call_the_network():
    root = Path(__file__).resolve().parents[1] / "app"
    paths = [
        root / "services" / "passwords.py",
        root / "services" / "social.py",
        root / "routers" / "social.py",
    ]
    text = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    for banned in ("import requests", "from requests", "httpx", "urllib", "finnhub", "socket.socket"):
        assert banned not in text


def _table_names(path: Path) -> set[str]:
    conn = sqlite3.connect(path)
    try:
        return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()
