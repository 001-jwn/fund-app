"""BE7-2: calm notification preferences and the offline alert evaluator."""

from __future__ import annotations

import json
import logging
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

USER_NOT_FOUND = "We couldn't find your saved picks. Please choose your interests again."
BAD_REQUEST = "That didn't work. Please try again."
TOKEN = "ExponentPushToken[test]"
# 15:00 UTC is 10:00 in New York (EST) and 07:00 in Los Angeles (PST) on this date.
NOW = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)
# 15:00 UTC is 10:00 EST, so the quote's local day is 2026-11-04 in New York.
QUOTE = datetime(2026, 11, 4, 15, 0)


def _onboard(client, interests=("gaming",)):
    response = client.post("/onboarding", json={"interests": list(interests)})
    assert response.status_code == 200, response.text
    return response.json()["user_id"]


def _like(client, user_id, ticker):
    response = client.post("/like", json={"user_id": user_id, "ticker": ticker})
    assert response.status_code == 200, response.text


def _block_network(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("network call")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    import httpx

    monkeypatch.setattr(httpx, "post", boom)


def _set_company(ticker, **fields):
    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    try:
        company = session.get(Company, ticker)
        assert company is not None
        for key, value in fields.items():
            setattr(company, key, value)
        session.commit()
    finally:
        session.close()


def _deliveries(user_id=None):
    from app.db import SessionLocal
    from app.models import NotificationDelivery

    session = SessionLocal()
    try:
        query = session.query(NotificationDelivery).order_by(NotificationDelivery.id)
        if user_id is not None:
            query = query.filter(NotificationDelivery.user_id == user_id)
        return [
            (row.user_id, row.ticker, row.event_type, row.event_key, row.title, row.body)
            for row in query.all()
        ]
    finally:
        session.close()


def _preference_row(user_id):
    from app.db import SessionLocal
    from app.models import NotificationPreference

    session = SessionLocal()
    try:
        return session.get(NotificationPreference, user_id)
    finally:
        session.close()


def _enable(client, user_id, token=TOKEN, **prefs):
    registered = client.post(
        "/notifications/register",
        json={"user_id": user_id, "expo_push_token": token},
    )
    assert registered.status_code == 200, registered.text
    updated = client.put(
        "/notifications/preferences",
        json={"user_id": user_id, "enabled": True, **prefs},
    )
    assert updated.status_code == 200, updated.text
    return updated.json()


def _sender(sent):
    def send(token, title, body):
        sent.append((token, title, body))

    return send


def _at(hour, minute, zone="America/New_York", day=12):
    return datetime(2026, 12, day, hour, minute, tzinfo=ZoneInfo(zone))


def test_quiet_hour_windows_cover_overnight_and_daytime():
    from app.services.notifications import in_quiet_hours

    overnight = ("22:00", "08:00")
    assert in_quiet_hours(time(22, 0), *overnight) is True
    assert in_quiet_hours(time(23, 30), *overnight) is True
    assert in_quiet_hours(time(0, 0), *overnight) is True
    assert in_quiet_hours(time(7, 59), *overnight) is True
    assert in_quiet_hours(time(8, 0), *overnight) is False
    assert in_quiet_hours(time(21, 59), *overnight) is False
    daytime = ("12:00", "14:00")
    assert in_quiet_hours(time(12, 0), *daytime) is True
    assert in_quiet_hours(time(13, 59), *daytime) is True
    assert in_quiet_hours(time(14, 0), *daytime) is False
    assert in_quiet_hours(time(11, 59), *daytime) is False
    assert in_quiet_hours(time(9, 0), "09:00", "09:00") is False


def test_preference_endpoints_validate_and_keep_the_server_cap(client):
    missing = client.get("/notifications/preferences", params={"user_id": "nobody"})
    assert missing.status_code == 404
    assert missing.json() == {"detail": USER_NOT_FOUND, "code": "not_found"}

    user_id = _onboard(client)
    defaults = client.get("/notifications/preferences", params={"user_id": user_id})
    assert defaults.status_code == 200
    assert defaults.json() == {
        "user_id": user_id,
        "enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "08:00",
        "timezone": "America/New_York",
        "alert_big_moves": True,
        "alert_earnings": True,
        "alert_sec_filings": True,
        "max_per_day": 2,
        "has_push_token": False,
    }
    assert _preference_row(user_id) is None

    unknown = client.put(
        "/notifications/preferences",
        json={"user_id": "nobody", "enabled": True},
    )
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "not_found"

    for bad in ("24:00", "23:60", "7:00", "22:00:00", "noon"):
        rejected = client.put(
            "/notifications/preferences",
            json={"user_id": user_id, "quiet_hours_start": bad},
        )
        assert rejected.status_code == 400, bad
        assert rejected.json() == {"detail": BAD_REQUEST, "code": "bad_request"}
        assert bad not in rejected.text
    bad_zone = client.put(
        "/notifications/preferences",
        json={"user_id": user_id, "timezone": "Not/AZone"},
    )
    assert bad_zone.status_code == 400
    assert bad_zone.json()["code"] == "bad_request"
    assert "Not/AZone" not in bad_zone.text
    assert _preference_row(user_id) is None

    created = client.put(
        "/notifications/preferences",
        json={"user_id": user_id, "enabled": True, "max_per_day": 9, "has_push_token": True},
    )
    assert created.status_code == 200
    assert created.json()["enabled"] is True
    assert created.json()["max_per_day"] == 2
    assert created.json()["has_push_token"] is False

    kept = client.put(
        "/notifications/preferences",
        json={
            "user_id": user_id,
            "quiet_hours_start": " 21:00 ",
            "quiet_hours_end": "09:00",
            "timezone": " America/Los_Angeles ",
            "alert_earnings": False,
        },
    )
    assert kept.status_code == 200
    body = kept.json()
    assert body["enabled"] is True
    assert body["quiet_hours_start"] == "21:00"
    assert body["quiet_hours_end"] == "09:00"
    assert body["timezone"] == "America/Los_Angeles"
    assert body["alert_earnings"] is False
    assert body["alert_big_moves"] is True
    assert body["alert_sec_filings"] is True
    assert body["max_per_day"] == 2

    edges = client.put(
        "/notifications/preferences",
        json={"user_id": user_id, "quiet_hours_start": "00:00", "quiet_hours_end": "23:59", "timezone": "UTC"},
    )
    assert edges.status_code == 200
    assert edges.json()["quiet_hours_start"] == "00:00"
    assert edges.json()["quiet_hours_end"] == "23:59"
    assert edges.json()["timezone"] == "UTC"
    assert edges.json()["alert_earnings"] is False

    broken = client.put(
        "/notifications/preferences",
        json={"user_id": user_id, "quiet_hours_end": "25:99"},
    )
    assert broken.status_code == 400
    again = client.get("/notifications/preferences", params={"user_id": user_id})
    assert again.json()["quiet_hours_end"] == "23:59"
    assert again.json()["enabled"] is True

    empty = client.put("/notifications/preferences", json={})
    assert empty.status_code == 422
    assert empty.json()["code"] == "bad_request"
    assert "user_id" not in empty.text


def test_register_stores_a_token_without_returning_it(client):
    user_id = _onboard(client)
    missing_user = client.post(
        "/notifications/register",
        json={"user_id": "nobody", "expo_push_token": "   "},
    )
    assert missing_user.status_code == 404
    assert missing_user.json()["code"] == "not_found"

    blank = client.post(
        "/notifications/register",
        json={"user_id": user_id, "expo_push_token": "   "},
    )
    assert blank.status_code == 400
    assert blank.json() == {"detail": BAD_REQUEST, "code": "bad_request"}
    assert _preference_row(user_id) is None

    registered = client.post(
        "/notifications/register",
        json={"user_id": user_id, "expo_push_token": f"  {TOKEN}  "},
    )
    assert registered.status_code == 200
    assert registered.json() == {"ok": True, "user_id": user_id, "registered": True}
    prefs = client.get("/notifications/preferences", params={"user_id": user_id})
    assert prefs.json()["has_push_token"] is True
    assert prefs.json()["enabled"] is False
    assert TOKEN not in prefs.text
    assert "expo_push_token" not in prefs.json()

    turned_on = client.put(
        "/notifications/preferences",
        json={"user_id": user_id, "enabled": True},
    )
    assert turned_on.json()["enabled"] is True
    again = client.post(
        "/notifications/register",
        json={"user_id": user_id, "expo_push_token": "ExponentPushToken[next]"},
    )
    assert again.status_code == 200
    current = client.get("/notifications/preferences", params={"user_id": user_id})
    assert current.json()["enabled"] is True
    assert current.json()["has_push_token"] is True
    assert "ExponentPushToken" not in current.text


def test_big_moves_dedupe_and_ignore_small_changes(client, monkeypatch):
    _block_network(monkeypatch)
    user_id = _onboard(client)
    _like(client, user_id, "NVDA")
    _enable(client, user_id)
    _set_company("NVDA", price_change_percent=4.99, latest_quote_at=QUOTE)
    from app.services.notifications import evaluate_calm_alerts

    sent = []
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 0
    assert _deliveries() == []

    _set_company("NVDA", price_change_percent=5.0, latest_quote_at=QUOTE)
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 1
    assert sent == [(TOKEN, "Big move", "NVIDIA is up 5.0%.")]
    assert _deliveries() == [
        (user_id, "NVDA", "big_move", "big_move:NVDA:2026-11-04:up", "Big move", "NVIDIA is up 5.0%.")
    ]
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 0
    assert len(sent) == 1

    _set_company("NVDA", price_change_percent=-5.0, latest_quote_at=QUOTE)
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 1
    assert sent[-1] == (TOKEN, "Big move", "NVIDIA is down 5.0%.")
    assert _deliveries()[-1][3] == "big_move:NVDA:2026-11-04:down"


def test_quiet_hours_follow_the_user_clock(client, monkeypatch):
    _block_network(monkeypatch)
    user_id = _onboard(client)
    _like(client, user_id, "NVDA")
    _enable(client, user_id)
    _set_company("NVDA", price_change_percent=6.0, latest_quote_at=QUOTE)
    from app.services.notifications import evaluate_calm_alerts

    sent = []
    for moment in (_at(23, 30), _at(7, 59), _at(22, 0)):
        assert evaluate_calm_alerts(now=moment, send=_sender(sent)) == 0
    assert sent == []
    assert evaluate_calm_alerts(now=_at(8, 0), send=_sender(sent)) == 1
    assert len(_deliveries()) == 1

    daytime = _onboard(client)
    _like(client, daytime, "AMD")
    _enable(client, daytime, token="ExponentPushToken[day]", quiet_hours_start="12:00", quiet_hours_end="14:00")
    _set_company("AMD", price_change_percent=6.5, latest_quote_at=QUOTE)
    day_sent = []
    assert evaluate_calm_alerts(now=_at(12, 0), send=_sender(day_sent)) == 0
    assert evaluate_calm_alerts(now=_at(13, 59), send=_sender(day_sent)) == 0
    assert evaluate_calm_alerts(now=_at(14, 0), send=_sender(day_sent)) == 1
    assert day_sent == [("ExponentPushToken[day]", "Big move", "AMD is up 6.5%.")]


def test_quiet_hours_use_each_users_timezone(client, monkeypatch):
    _block_network(monkeypatch)
    eastern = _onboard(client)
    pacific = _onboard(client)
    _like(client, eastern, "NVDA")
    _like(client, pacific, "NVDA")
    _enable(client, eastern, token="ExponentPushToken[east]")
    _enable(
        client,
        pacific,
        token="ExponentPushToken[west]",
        timezone="America/Los_Angeles",
    )
    _set_company("NVDA", price_change_percent=8.0, latest_quote_at=QUOTE)
    from app.services.notifications import evaluate_calm_alerts

    sent = []
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 1
    assert sent == [("ExponentPushToken[east]", "Big move", "NVIDIA is up 8.0%.")]
    later = datetime(2026, 12, 12, 16, 30, tzinfo=timezone.utc)
    assert evaluate_calm_alerts(now=later, send=_sender(sent)) == 1
    assert sent[1][0] == "ExponentPushToken[west]"
    owners = [row[0] for row in _deliveries()]
    assert owners == [eastern, pacific]


def test_daily_cap_is_two_and_resets_on_the_next_local_day(client, monkeypatch):
    _block_network(monkeypatch)
    user_id = _onboard(client)
    for ticker in ("AMD", "MSFT", "NVDA"):
        _like(client, user_id, ticker)
        _set_company(ticker, price_change_percent=6.0, latest_quote_at=QUOTE)
    _enable(client, user_id)
    from app.services.notifications import evaluate_calm_alerts

    sent = []
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 2
    assert [item[1] for item in _deliveries()] == ["AMD", "MSFT"]
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 0
    assert len(sent) == 2

    next_day = NOW + timedelta(days=1)
    assert evaluate_calm_alerts(now=next_day, send=_sender(sent)) == 1
    assert [item[1] for item in _deliveries()] == ["AMD", "MSFT", "NVDA"]
    assert len(sent) == 3


def test_alerts_require_a_like_an_enabled_token_and_the_matching_switch(client, monkeypatch):
    _block_network(monkeypatch)
    user_id = _onboard(client)
    _like(client, user_id, "NVDA")
    _set_company("NVDA", price_change_percent=1.0, latest_quote_at=QUOTE)
    _set_company("AMD", price_change_percent=9.0, latest_quote_at=QUOTE)
    _set_company("MSFT", price_change_percent=9.0, latest_quote_at=QUOTE)
    from app.db import SessionLocal, utcnow
    from app.models import Match
    from app.services.notifications import evaluate_calm_alerts

    session = SessionLocal()
    try:
        session.add(Match(user_id=user_id, ticker="MSFT", created_at=utcnow()))
        session.commit()
    finally:
        session.close()

    _enable(client, user_id)
    sent = []
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 0

    _like(client, user_id, "AMD")
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 1
    assert _deliveries()[0][1] == "AMD"

    client.post("/dislike", json={"user_id": user_id, "ticker": "AMD"})
    _set_company("AMD", price_change_percent=-8.0, latest_quote_at=datetime(2026, 11, 5, 15, 0))
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 0
    assert len(_deliveries()) == 1
    client.put("/notifications/preferences", json={"user_id": user_id, "enabled": False})

    quiet_user = _onboard(client)
    _like(client, quiet_user, "NVDA")
    _set_company("NVDA", price_change_percent=7.0, latest_quote_at=QUOTE)
    client.put("/notifications/preferences", json={"user_id": quiet_user, "enabled": True})
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 0

    registered = client.post(
        "/notifications/register",
        json={"user_id": quiet_user, "expo_push_token": TOKEN},
    )
    assert registered.status_code == 200
    client.put(
        "/notifications/preferences",
        json={"user_id": quiet_user, "alert_big_moves": False, "alert_earnings": True},
    )
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 0


def test_earnings_and_sec_filings_alert_only_when_fresh(client, monkeypatch):
    _block_network(monkeypatch)
    user_id = _onboard(client)
    _like(client, user_id, "NVDA")
    _enable(
        client,
        user_id,
        alert_big_moves=False,
        alert_earnings=True,
        alert_sec_filings=False,
    )
    from app.db import SessionLocal, utcnow
    from app.models import EarningsCalendar, SecFiling
    from app.services.notifications import evaluate_calm_alerts

    session = SessionLocal()
    try:
        session.add(
            EarningsCalendar(
                ticker="NVDA",
                report_date="2026-12-13",
                hour="amc",
                fetched_at=utcnow(),
            )
        )
        session.commit()
    finally:
        session.close()

    sent = []
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 0
    session = SessionLocal()
    try:
        row = session.get(EarningsCalendar, "NVDA")
        row.report_date = "2026-12-12"
        session.commit()
    finally:
        session.close()
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 1
    assert sent == [(TOKEN, "Results", "NVIDIA shared quarterly results.")]
    assert _deliveries()[0][2:4] == ("earnings", "earnings:NVDA:2026-12-12")
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 0

    client.put(
        "/notifications/preferences",
        json={"user_id": user_id, "alert_earnings": False, "alert_sec_filings": True},
    )
    summary = "NVIDIA filed an SEC filing about a leadership change."
    accepted = NOW.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    old = (NOW - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def add_filing(**fields):
        session = SessionLocal()
        try:
            session.add(SecFiling(**fields))
            session.commit()
        finally:
            session.close()

    add_filing(
        accession="0000000000-26-000001",
        ticker="NVDA",
        cik="0001045810",
        form="8-K",
        accepted_at=accepted,
        items="5.02",
        h3_candidate=True,
        h3_category="leadership",
        verified=False,
        summary_plain=summary,
    )
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 0

    add_filing(
        accession="0000000000-26-000002",
        ticker="NVDA",
        cik="0001045810",
        form="8-K",
        accepted_at=old,
        items="5.02",
        h3_candidate=True,
        h3_category="leadership",
        verified=True,
        summary_plain=summary,
    )
    add_filing(
        accession="0000000000-26-000003",
        ticker="NVDA",
        cik="0001045810",
        form="8-K/A",
        accepted_at=accepted,
        items="5.02",
        h3_candidate=True,
        h3_category="leadership",
        verified=True,
        summary_plain=summary,
    )
    add_filing(
        accession="0000000000-26-000004",
        ticker="AMD",
        cik="0000002488",
        form="8-K",
        accepted_at=accepted,
        items="5.02",
        h3_candidate=True,
        h3_category="leadership",
        verified=True,
        summary_plain="AMD filed an SEC filing.",
    )
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 0

    add_filing(
        accession="0000000000-26-000005",
        ticker="NVDA",
        cik="0001045810",
        form="8-K",
        accepted_at=accepted,
        items="2.02",
        h3_candidate=True,
        h3_category="earnings",
        verified=True,
        summary_plain="NVIDIA shared quarterly results in an SEC filing.",
    )
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 0

    client.put("/notifications/preferences", json={"user_id": user_id, "alert_earnings": True})
    assert evaluate_calm_alerts(now=NOW, send=_sender(sent)) == 1
    assert sent[-1][1:] == ("Results", "NVIDIA shared quarterly results in an SEC filing.")
    assert _deliveries()[-1][2:4] == ("earnings", "earnings:NVDA:0000000000-26-000005")

    client.put(
        "/notifications/preferences",
        json={"user_id": user_id, "alert_earnings": False, "alert_sec_filings": True},
    )
    add_filing(
        accession="0000000000-26-000006",
        ticker="NVDA",
        cik="0001045810",
        form="8-K",
        accepted_at=accepted,
        items="5.02",
        h3_candidate=True,
        h3_category="leadership",
        verified=True,
        summary_plain=summary,
    )
    # The two earnings notices already used today's cap. The filing is still fresh tomorrow.
    next_day = NOW + timedelta(days=1)
    assert evaluate_calm_alerts(now=next_day, send=_sender(sent)) == 1
    assert sent[-1] == (TOKEN, "SEC filing", summary)
    assert _deliveries()[-1][2:4] == ("sec_filing", "sec_filing:0000000000-26-000006")
    assert evaluate_calm_alerts(now=next_day, send=_sender(sent)) == 0


def test_failed_push_is_not_recorded_and_the_default_sender_stays_offline(client, monkeypatch, caplog):
    _block_network(monkeypatch)
    user_id = _onboard(client)
    _like(client, user_id, "NVDA")
    _enable(client, user_id)
    _set_company("NVDA", price_change_percent=6.0, latest_quote_at=QUOTE)
    from app.services.notifications import (
        EXPO_PUSH_URL,
        default_expo_post,
        evaluate_calm_alerts,
        raise_for_expo_body,
        send_expo_push,
    )

    def explode(_token, _title, _body):
        raise RuntimeError("ExponentPushToken[secret] postgresql://dbsecret@host/fund")

    with caplog.at_level(logging.WARNING, logger="fund.notifications"):
        assert evaluate_calm_alerts(now=NOW, send=explode) == 0
    assert _deliveries() == []
    assert "secret" not in caplog.text
    assert "postgresql://" not in caplog.text
    assert "dbsecret" not in caplog.text

    captured = []

    def post(url, payload):
        captured.append((url, payload))

    send_expo_push(TOKEN, "Big move", "NVIDIA is up 6.0%.", post=post)
    assert captured == [
        (
            EXPO_PUSH_URL,
            {
                "to": TOKEN,
                "title": "Big move",
                "body": "NVIDIA is up 6.0%.",
                "priority": "default",
            },
        )
    ]
    assert "dbsecret" not in json.dumps(captured)

    try:
        default_expo_post(EXPO_PUSH_URL, {"to": TOKEN, "title": "Big move", "body": "Hi"})
    except RuntimeError as exc:
        assert "disabled" in str(exc)
        assert TOKEN not in str(exc)
    else:
        raise AssertionError("default Expo POST ran during tests")

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "data": {
                    "status": "error",
                    "message": "ExponentPushToken[secret] DeviceNotRegistered",
                }
            }

    def http_post(_url, json, timeout):  # noqa: A002
        return Response()

    import httpx

    monkeypatch.setattr("app.services.notifications.push_transport_disabled", lambda: False)
    monkeypatch.setattr(httpx, "post", http_post)
    try:
        default_expo_post(EXPO_PUSH_URL, {"to": TOKEN, "title": "Big move", "body": "Hi"})
    except RuntimeError as exc:
        assert "secret" not in str(exc)
        assert "DeviceNotRegistered" not in str(exc)
    else:
        raise AssertionError("an Expo error was treated as sent")

    try:
        raise_for_expo_body({"data": [{"status": "error", "message": "secret-token"}]})
    except RuntimeError as exc:
        assert "secret-token" not in str(exc)
    else:
        raise AssertionError("batch error was ignored")

    assert evaluate_calm_alerts(now=NOW) == 0
    assert _deliveries() == []
