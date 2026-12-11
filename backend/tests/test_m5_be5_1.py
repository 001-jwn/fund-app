"""BE5-1: snapshot liked_price and report the move since the like.

Prices below are fixtures, not market data. These tests do not call Finnhub or SEC.
"""

from __future__ import annotations

import inspect
import math
import sqlite3
from datetime import datetime

from fastapi.testclient import TestClient

from app.schemas import CardOut, MatchOut

# 2026-11-04 04:30 UTC is a usable quote time for the shared price check.
QUOTE = datetime(2026, 11, 4, 4, 30)

INSIGHT_KEYS = (
    "how_they_make_money",
    "bull_case",
    "bear_case",
    "sparkline_points",
)


def _onboard(client, interests=("gaming",)):
    response = client.post("/onboarding", json={"interests": list(interests)})
    assert response.status_code == 200, response.text
    return response.json()["user_id"]


def _block_network(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("network call")

    monkeypatch.setattr("urllib.request.urlopen", boom)


def _set_company(ticker, **fields):
    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    company = session.get(Company, ticker)
    assert company is not None
    for key, value in fields.items():
        setattr(company, key, value)
    session.commit()
    session.close()


def _quote(price, percent=1.25):
    return {
        "current_price": price,
        "price_change_percent": percent,
        "latest_quote_at": QUOTE,
    }


def _like_row(user_id, ticker):
    from app.db import SessionLocal
    from app.models import Like

    session = SessionLocal()
    row = session.get(Like, (user_id, ticker))
    if row is None:
        session.close()
        return None
    snapshot = (row.liked_price, row.created_at)
    session.close()
    return snapshot


def _matches(client, user_id):
    response = client.get("/matches", params={"user_id": user_id})
    assert response.status_code == 200, response.text
    return response.json()["matches"]


def _match(client, user_id, ticker):
    return next(item for item in _matches(client, user_id) if item["ticker"] == ticker)


def _like(client, user_id, ticker):
    response = client.post("/like", json={"user_id": user_id, "ticker": ticker})
    assert response.status_code == 200, response.text
    assert response.json() == {
        "ok": True,
        "user_id": user_id,
        "ticker": ticker,
        "matched": True,
    }
    return response


def _assert_empty_copy(payload):
    assert payload["how_they_make_money"] is None
    assert payload["bull_case"] is None
    assert payload["bear_case"] is None
    assert payload["sparkline_points"] == []


def _like_identity(db_file):
    conn = sqlite3.connect(db_file)
    try:
        return conn.execute(
            "SELECT user_id, ticker, created_at FROM likes ORDER BY ticker"
        ).fetchall()
    finally:
        conn.close()


def _like_columns(db_file):
    conn = sqlite3.connect(db_file)
    try:
        return list(conn.execute("PRAGMA table_info(likes)"))
    finally:
        conn.close()


def _remove_liked_price_column(db_file) -> None:
    """Rewrite likes so it matches a database created before BE5-1."""
    conn = sqlite3.connect(db_file)
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        names = [row[1] for row in conn.execute("PRAGMA table_info(likes)")]
        assert "liked_price" in names
        conn.execute("ALTER TABLE likes RENAME TO likes_pre_m5")
        conn.execute(
            """
            CREATE TABLE likes (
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
            "INSERT INTO likes (user_id, ticker, created_at) "
            "SELECT user_id, ticker, created_at FROM likes_pre_m5"
        )
        conn.execute("DROP TABLE likes_pre_m5")
        conn.commit()
    finally:
        conn.close()


# --- Pure checks ---------------------------------------------------------------


def test_snapshot_liked_price_keeps_only_a_positive_finite_number():
    from app.routers.swipes import _snapshot_liked_price

    assert _snapshot_liked_price(210.5) == 210.5
    assert _snapshot_liked_price(10) == 10.0
    assert _snapshot_liked_price(0.01) == 0.01
    for price in (None, 0, 0.0, -0.0, -3.5, True, False, "210.5", math.nan, math.inf, -math.inf):
        assert _snapshot_liked_price(price) is None


def test_pct_since_liked_rounds_moves_and_refuses_bad_prices():
    from app.routers.matches import pct_since_liked, stored_liked_price

    assert pct_since_liked(100.0, 110.0, True) == 10.0
    assert pct_since_liked(100.0, 90.0, True) == -10.0
    assert pct_since_liked(100.0, 100.0, True) == 0.0
    assert pct_since_liked(3.0, 1.0, True) == -66.67
    assert pct_since_liked(80.0, 100.0, True) == 25.0

    for liked, current, available in (
        (None, 110.0, True),
        (100.0, None, True),
        (0.0, 110.0, True),
        (-5.0, 110.0, True),
        (100.0, 0.0, True),
        (100.0, -4.0, True),
        (100.0, 110.0, False),
        (math.inf, 110.0, True),
        (100.0, math.inf, True),
        (math.nan, 110.0, True),
        (100.0, math.nan, True),
        (True, 110.0, True),
    ):
        assert pct_since_liked(liked, current, available) is None

    assert stored_liked_price(None) is None
    assert stored_liked_price(math.inf) is None
    assert stored_liked_price(math.nan) is None
    assert stored_liked_price(True) is None
    assert stored_liked_price(0) == 0.0
    assert stored_liked_price(-5) == -5.0
    assert stored_liked_price(210.5) == 210.5


# --- Startup migration ---------------------------------------------------------


def test_fresh_database_already_has_one_liked_price_column(client):
    from app.db import ENGINE, init_db

    init_db()
    with ENGINE.begin() as conn:
        names = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(likes)")]
    assert names.count("liked_price") == 1


def test_pre_m5_database_keeps_existing_likes_null(tmp_path, monkeypatch):
    db_file = tmp_path / "pre_m5.db"
    url = "sqlite:///" + db_file.resolve().as_posix()
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("FINNHUB_API_KEY", "")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "0")
    monkeypatch.setenv("SEC_USER_AGENT", "")
    monkeypatch.delenv("FUND_COLLAB_SIGNALS", raising=False)
    _block_network(monkeypatch)

    import app.db as dbmod
    from app.models import Company, CompanyInterest, Like, Match, User, UserInterest

    engine = dbmod.configure_engine(url)
    dbmod.Base.metadata.create_all(engine)
    nvda_at = datetime(2026, 11, 1, 15, 0, 0)
    amd_at = datetime(2026, 11, 2, 16, 30, 0)
    session = dbmod.SessionLocal()
    session.add(User(id="pre-m5", created_at=nvda_at))
    session.add(UserInterest(user_id="pre-m5", interest="gaming"))
    session.add(
        Company(
            ticker="NVDA",
            company_name="NVIDIA Corporation",
            short_name="NVIDIA",
            status="active",
            holder_count=7,
            **_quote(210.5),
        )
    )
    session.add(
        Company(
            ticker="AMD",
            company_name="Advanced Micro Devices, Inc.",
            short_name="AMD",
            status="active",
            holder_count=3,
            **_quote(120.0),
        )
    )
    session.flush()
    session.add(CompanyInterest(ticker="NVDA", interest="gaming", why_line="WHY-NVDA"))
    session.add(CompanyInterest(ticker="AMD", interest="gaming", why_line="WHY-AMD"))
    session.add(Like(user_id="pre-m5", ticker="NVDA", created_at=nvda_at))
    session.add(Like(user_id="pre-m5", ticker="AMD", created_at=amd_at))
    session.add(Match(user_id="pre-m5", ticker="NVDA", created_at=nvda_at))
    session.add(Match(user_id="pre-m5", ticker="AMD", created_at=amd_at))
    session.commit()
    session.close()
    engine.dispose()

    _remove_liked_price_column(db_file)
    assert "liked_price" not in [row[1] for row in _like_columns(db_file)]
    before = _like_identity(db_file)
    assert [row[1] for row in before] == ["AMD", "NVDA"]

    from app.main import create_app

    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200
        # A second startup must not try to add the column again.
        dbmod.init_db()

        session = dbmod.SessionLocal()
        nvda = session.get(Company, "NVDA")
        amd = session.get(Company, "AMD")
        assert nvda is not None and amd is not None
        assert nvda.holder_count == 7
        assert amd.holder_count == 3
        assert nvda.current_price == 210.5
        assert amd.current_price == 120.0
        assert nvda.company_name == "NVIDIA Corporation"
        likes = session.query(Like).order_by(Like.ticker).all()
        assert [(row.ticker, row.liked_price) for row in likes] == [("AMD", None), ("NVDA", None)]
        session.close()

        listed = _matches(client, "pre-m5")
        assert [item["ticker"] for item in listed] == ["AMD", "NVDA"]
        for item, price in zip(listed, (120.0, 210.5)):
            assert item["liked_price"] is None
            assert item["pct_since_liked"] is None
            assert item["price_available"] is True
            assert item["current_price"] == price
            assert item["sparkline_points"] == []
            assert item["how_they_make_money"]
            assert item["bull_case"]
            assert item["bear_case"]

        _set_company("MSFT", **_quote(80.0))
        _like(client, "pre-m5", "MSFT")
        session = dbmod.SessionLocal()
        prices = {
            row.ticker: row.liked_price
            for row in session.query(Like).filter(Like.user_id == "pre-m5").all()
        }
        session.close()
        assert prices == {"AMD": None, "NVDA": None, "MSFT": 80.0}
        msft = _match(client, "pre-m5", "MSFT")
        assert msft["liked_price"] == 80.0
        assert msft["pct_since_liked"] == 0.0

    names = [row[1] for row in _like_columns(db_file)]
    assert names.count("liked_price") == 1
    info = {row[1]: row for row in _like_columns(db_file)}
    column = info["liked_price"]
    assert column[2].upper() == "FLOAT"
    assert column[3] == 0
    assert column[4] is None
    after = {row[1]: row for row in _like_identity(db_file)}
    for row in before:
        assert after[row[1]] == row
    conn = sqlite3.connect(db_file)
    try:
        stored = conn.execute(
            "SELECT ticker, liked_price FROM likes WHERE user_id = 'pre-m5' ORDER BY ticker"
        ).fetchall()
    finally:
        conn.close()
    assert stored == [("AMD", None), ("MSFT", 80.0), ("NVDA", None)]


# --- POST /like ----------------------------------------------------------------


def test_like_snapshots_the_cached_price_and_preserves_it(client, monkeypatch):
    _block_network(monkeypatch)
    user_id = _onboard(client)
    other_id = _onboard(client)
    _set_company("NVDA", **_quote(100.0))
    _like(client, user_id, "NVDA")
    liked_price, created_at = _like_row(user_id, "NVDA")
    assert liked_price == 100.0
    assert created_at is not None

    _set_company("NVDA", **_quote(150.0))
    _like(client, user_id, "NVDA")
    again_price, again_at = _like_row(user_id, "NVDA")
    assert again_price == 100.0
    assert again_at == created_at

    _set_company("NVDA", **_quote(130.0))
    _like(client, other_id, "NVDA")
    assert _like_row(other_id, "NVDA")[0] == 130.0
    assert _like_row(user_id, "NVDA")[0] == 100.0

    match = _match(client, user_id, "NVDA")
    assert match["liked_price"] == 100.0
    assert match["current_price"] == 130.0
    assert match["pct_since_liked"] == 30.0
    # Reading matches does not rewrite the snapshot.
    assert _like_row(user_id, "NVDA") == (100.0, created_at)


def test_like_stores_none_for_a_missing_or_non_positive_price(client, monkeypatch):
    _block_network(monkeypatch)
    user_id = _onboard(client)
    _set_company("NVDA", **_quote(None))
    _like(client, user_id, "NVDA")
    assert _like_row(user_id, "NVDA")[0] is None
    hidden = _match(client, user_id, "NVDA")
    assert hidden["liked_price"] is None
    assert hidden["pct_since_liked"] is None

    # The original NULL stays put even after a real price arrives.
    _set_company("NVDA", **_quote(100.0))
    _like(client, user_id, "NVDA")
    assert _like_row(user_id, "NVDA")[0] is None
    still_null = _match(client, user_id, "NVDA")
    assert still_null["liked_price"] is None
    assert still_null["current_price"] == 100.0
    assert still_null["price_available"] is True
    assert still_null["pct_since_liked"] is None

    removed = client.post("/unlike", json={"user_id": user_id, "ticker": "NVDA"})
    assert removed.status_code == 200
    assert _like_row(user_id, "NVDA") is None

    for price in (None, 0, 0.0, -0.0, -3.5, math.inf, -math.inf, math.nan):
        _set_company("NVDA", **_quote(price))
        _like(client, user_id, "NVDA")
        assert _like_row(user_id, "NVDA")[0] is None
        assert client.post("/unlike", json={"user_id": user_id, "ticker": "NVDA"}).status_code == 200


def test_new_like_after_dislike_or_unlike_snapshots_again(client, monkeypatch):
    _block_network(monkeypatch)
    user_id = _onboard(client)
    _set_company("NVDA", **_quote(40.0))
    _like(client, user_id, "NVDA")
    assert _like_row(user_id, "NVDA")[0] == 40.0

    _set_company("NVDA", **_quote(55.0))
    disliked = client.post("/dislike", json={"user_id": user_id, "ticker": "NVDA"})
    assert disliked.status_code == 200
    assert _like_row(user_id, "NVDA") is None
    _like(client, user_id, "NVDA")
    assert _like_row(user_id, "NVDA")[0] == 55.0
    assert _match(client, user_id, "NVDA")["pct_since_liked"] == 0.0

    _set_company("AMD", **_quote(70.0))
    _like(client, user_id, "AMD")
    assert _like_row(user_id, "AMD")[0] == 70.0
    _set_company("AMD", **_quote(91.0))
    unliked = client.post("/unlike", json={"user_id": user_id, "ticker": "AMD"})
    assert unliked.status_code == 200
    assert _like_row(user_id, "AMD") is None
    _like(client, user_id, "AMD")
    assert _like_row(user_id, "AMD")[0] == 91.0
    amd = _match(client, user_id, "AMD")
    assert amd["liked_price"] == 91.0
    assert amd["current_price"] == 91.0
    assert amd["pct_since_liked"] == 0.0


# --- GET /matches --------------------------------------------------------------


def test_matches_report_the_percent_move_since_the_like(client, monkeypatch):
    _block_network(monkeypatch)
    user_id = _onboard(client)
    _set_company("NVDA", **_quote(100.0))
    _like(client, user_id, "NVDA")

    _set_company("NVDA", **_quote(110.0))
    up = _match(client, user_id, "NVDA")
    assert up["liked_price"] == 100.0
    assert up["current_price"] == 110.0
    assert up["price_available"] is True
    assert up["pct_since_liked"] == 10.0

    _set_company("NVDA", **_quote(90.0))
    down = _match(client, user_id, "NVDA")
    assert down["pct_since_liked"] == -10.0
    assert down["liked_price"] == 100.0

    _set_company("NVDA", **_quote(100.0))
    flat = _match(client, user_id, "NVDA")
    assert flat["pct_since_liked"] == 0.0
    assert flat["pct_since_liked"] is not None

    _set_company("NVDA", **_quote(1.0))
    from app.db import SessionLocal
    from app.models import Like

    session = SessionLocal()
    row = session.get(Like, (user_id, "NVDA"))
    row.liked_price = 3.0
    session.commit()
    session.close()
    rounded = _match(client, user_id, "NVDA")
    assert rounded["liked_price"] == 3.0
    assert rounded["pct_since_liked"] == -66.67

    _set_company("NVDA", current_price=110.0, price_change_percent=1.25, latest_quote_at=None)
    stale = _match(client, user_id, "NVDA")
    assert stale["price_available"] is False
    assert stale["current_price"] is None
    assert stale["liked_price"] == 3.0
    assert stale["pct_since_liked"] is None

    _set_company("NVDA", **_quote(110.0, percent=None))
    missing_percent = _match(client, user_id, "NVDA")
    assert missing_percent["price_available"] is False
    assert missing_percent["current_price"] is None
    assert missing_percent["pct_since_liked"] is None
    assert missing_percent["liked_price"] == 3.0

    for price in (None, 0, -4.0):
        _set_company("NVDA", **_quote(price))
        hidden = _match(client, user_id, "NVDA")
        assert hidden["price_available"] is False
        assert hidden["current_price"] is None
        assert hidden["liked_price"] == 3.0
        assert hidden["pct_since_liked"] is None

    session = SessionLocal()
    row = session.get(Like, (user_id, "NVDA"))
    row.liked_price = None
    session.commit()
    session.close()
    _set_company("NVDA", **_quote(110.0))
    missing_snapshot = _match(client, user_id, "NVDA")
    assert missing_snapshot["price_available"] is True
    assert missing_snapshot["current_price"] == 110.0
    assert missing_snapshot["liked_price"] is None
    assert missing_snapshot["pct_since_liked"] is None

    session = SessionLocal()
    row = session.get(Like, (user_id, "NVDA"))
    row.liked_price = 0
    session.commit()
    session.close()
    zero_snapshot = _match(client, user_id, "NVDA")
    assert zero_snapshot["liked_price"] == 0.0
    assert zero_snapshot["current_price"] == 110.0
    assert zero_snapshot["pct_since_liked"] is None

    session = SessionLocal()
    row = session.get(Like, (user_id, "NVDA"))
    row.liked_price = -5
    session.commit()
    session.close()
    negative_snapshot = _match(client, user_id, "NVDA")
    assert negative_snapshot["liked_price"] == -5.0
    assert negative_snapshot["pct_since_liked"] is None

    session = SessionLocal()
    row = session.get(Like, (user_id, "NVDA"))
    row.liked_price = math.inf
    session.commit()
    session.close()
    non_finite = _match(client, user_id, "NVDA")
    assert non_finite["liked_price"] is None
    assert non_finite["pct_since_liked"] is None


def test_match_without_a_like_row_has_no_snapshot(client, monkeypatch):
    _block_network(monkeypatch)
    from app.db import SessionLocal, utcnow
    from app.models import Match

    user_id = _onboard(client)
    _set_company("AMD", **_quote(80.0))
    session = SessionLocal()
    session.add(Match(user_id=user_id, ticker="AMD", created_at=utcnow()))
    session.commit()
    session.close()
    amd = _match(client, user_id, "AMD")
    assert amd["liked_price"] is None
    assert amd["pct_since_liked"] is None
    assert amd["current_price"] == 80.0
    assert amd["price_available"] is True


# --- Empty card copy -----------------------------------------------------------


def test_cards_and_matches_include_empty_insight_fields(client, monkeypatch):
    _block_network(monkeypatch)
    from app.models import Company, CompanyInterest
    from app.services.cards import public_card

    link = CompanyInterest(
        ticker="NVDA",
        interest="gaming",
        why_line="You picked Gaming — NVIDIA makes the graphics chips inside many gaming PCs.",
    )
    card = public_card(
        Company(ticker="NVDA", company_name="NVIDIA Corporation", status="active"),
        link,
    )
    _assert_empty_copy(card)
    other = public_card(
        Company(ticker="AMD", company_name="Advanced Micro Devices, Inc.", status="active"),
        link,
    )
    other["sparkline_points"].append(1.0)
    assert card["sparkline_points"] == []

    assert set(INSIGHT_KEYS) <= set(CardOut.model_fields)
    assert "liked_price" not in CardOut.model_fields
    assert "pct_since_liked" not in CardOut.model_fields
    assert set(MatchOut.model_fields) == set(CardOut.model_fields) | {
        "matched_at",
        "liked_price",
        "pct_since_liked",
    }
    for name in INSIGHT_KEYS[:3]:
        assert CardOut.model_fields[name].default is None
    assert CardOut.model_fields["sparkline_points"].default_factory is list
    assert MatchOut.model_fields["liked_price"].default is None
    assert MatchOut.model_fields["pct_since_liked"].default is None

    user_id = _onboard(client)
    cards = client.get("/cards", params={"user_id": user_id, "limit": 50})
    assert cards.status_code == 200, cards.text
    body = cards.json()["cards"]
    assert body
    for item in body:
        assert isinstance(item["sparkline_points"], list)
        assert "liked_price" not in item
        assert "pct_since_liked" not in item
        assert set(item) == set(CardOut.model_fields)

    _set_company("NVDA", **_quote(100.0))
    _like(client, user_id, "NVDA")
    match = _match(client, user_id, "NVDA")
    assert match["sparkline_points"] == []
    assert match["how_they_make_money"]
    assert match["liked_price"] == 100.0
    assert match["pct_since_liked"] == 0.0
    assert set(match) == set(MatchOut.model_fields)


def test_like_and_matches_make_no_network_calls(client, monkeypatch):
    from app.routers import matches as matches_mod
    from app.routers import swipes as swipes_mod

    calls = []

    def boom(*_args, **_kwargs):
        calls.append("network")
        raise AssertionError("network call")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    for module in (swipes_mod, matches_mod):
        source = inspect.getsource(module)
        assert "urlopen" not in source
        assert "finnhub" not in source.lower()
        assert "httpx" not in source
        assert "requests" not in source

    user_id = _onboard(client)
    _set_company("NVDA", **_quote(25.0))
    _like(client, user_id, "NVDA")
    listed = _matches(client, user_id)
    assert listed[0]["ticker"] == "NVDA"
    assert listed[0]["liked_price"] == 25.0
    assert calls == []
