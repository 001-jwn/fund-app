"""Card and match prices use the same check as the Updates price line.

Numbers below are fixtures, not market data. SQLite stores NaN as NULL, so a
NaN is checked on the company object. Infinite values survive and are checked
through GET /cards and GET /matches as well.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

import pytest

# 2026-11-04 04:30 UTC is 23:30 the previous evening in New York.
QUOTE = datetime(2026, 11, 4, 4, 30)
PRICE_LINE = "NVIDIA is up 1.3% (as of Nov 3), at US$210.50."


def _onboard(client):
    response = client.post("/onboarding", json={"interests": ["gaming"]})
    assert response.status_code == 200, response.text
    return response.json()["user_id"]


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


def _card(client, user_id, ticker="NVDA"):
    response = client.get("/cards", params={"user_id": user_id, "limit": 50})
    assert response.status_code == 200, response.text
    return next(card for card in response.json()["cards"] if card["ticker"] == ticker)


def _match_after_like(client, user_id, ticker="NVDA"):
    liked = client.post("/like", json={"user_id": user_id, "ticker": ticker})
    assert liked.status_code == 200, liked.text
    response = client.get("/matches", params={"user_id": user_id})
    assert response.status_code == 200, response.text
    return next(item for item in response.json()["matches"] if item["ticker"] == ticker)


def _assert_same_price_fields(card, match):
    assert match["current_price"] is None
    assert match["price_change_percent"] is None
    assert match["price_available"] is False
    assert set(match) == set(card) | {"matched_at", "liked_price", "pct_since_liked"}
    for key, value in card.items():
        assert match[key] == value
    assert match["matched_at"]


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param(
            {"current_price": 210.5, "price_change_percent": 1.26, "latest_quote_at": None},
            id="missing-quote-at",
        ),
        pytest.param(
            {"current_price": 0, "price_change_percent": 1.26, "latest_quote_at": QUOTE},
            id="zero-price",
        ),
        pytest.param(
            {"current_price": -3.5, "price_change_percent": 1.26, "latest_quote_at": QUOTE},
            id="negative-price",
        ),
        pytest.param(
            {"current_price": math.inf, "price_change_percent": 1.26, "latest_quote_at": QUOTE},
            id="infinite-price",
        ),
        pytest.param(
            {"current_price": -math.inf, "price_change_percent": 1.26, "latest_quote_at": QUOTE},
            id="negative-infinite-price",
        ),
        pytest.param(
            {"current_price": 210.5, "price_change_percent": math.inf, "latest_quote_at": QUOTE},
            id="infinite-percent",
        ),
        pytest.param(
            {"current_price": 210.5, "price_change_percent": -math.inf, "latest_quote_at": QUOTE},
            id="negative-infinite-percent",
        ),
        pytest.param(
            {"current_price": 210.5, "price_change_percent": None, "latest_quote_at": QUOTE},
            id="missing-percent",
        ),
    ],
)
def test_bad_quote_hides_the_price_on_the_card_and_the_match(client, fields):
    user_id = _onboard(client)
    before = _card(client, user_id)
    _set_company("NVDA", **fields)
    after = _card(client, user_id)
    assert after == before
    assert after["current_price"] is None
    assert after["price_change_percent"] is None
    assert after["price_available"] is False

    match = _match_after_like(client, user_id)
    _assert_same_price_fields(after, match)

    updates = client.get("/updates", params={"user_id": user_id})
    assert updates.status_code == 200, updates.text
    assert updates.json()["updates"] == []


def test_nan_price_or_percent_is_hidden(client):
    """NaN cannot be stored in SQLite. public_card is what GET /matches calls."""
    from app.models import Company, CompanyInterest
    from app.services.cards import public_card
    from app.services.updates import build_update

    link = CompanyInterest(
        ticker="NVDA",
        interest="gaming",
        why_line="You picked Gaming — NVIDIA makes the graphics chips inside many gaming PCs.",
    )
    for price, percent in (
        (math.nan, 1.26),
        (math.inf, 1.26),
        (-math.inf, 1.26),
        (210.5, math.nan),
        (210.5, math.inf),
        (210.5, -math.inf),
    ):
        company = Company(
            ticker="NVDA",
            company_name="NVIDIA Corporation",
            short_name="NVIDIA",
            current_price=price,
            price_change_percent=percent,
            latest_quote_at=QUOTE,
        )
        card = public_card(company, link)
        assert card["current_price"] is None
        assert card["price_change_percent"] is None
        assert card["price_available"] is False
        assert build_update(company) is None

    # A stored infinite price takes the same path through GET /cards and GET /matches.
    user_id = _onboard(client)
    before = _card(client, user_id)
    _set_company(
        "NVDA",
        current_price=math.nan,
        price_change_percent=1.26,
        latest_quote_at=QUOTE,
    )
    # The database turns NaN into NULL, which is already hidden.
    stored = _card(client, user_id)
    assert stored == before
    _set_company(
        "NVDA",
        current_price=210.5,
        price_change_percent=math.nan,
        latest_quote_at=QUOTE,
    )
    # A NaN percent is stored as NULL, so the price is hidden the same way a missing percent is.
    missing_percent = _card(client, user_id)
    assert missing_percent == before
    match = _match_after_like(client, user_id)
    _assert_same_price_fields(missing_percent, match)


def test_naive_and_aware_quote_times_still_show_the_price(client):
    from app.models import Company, CompanyInterest
    from app.services.cards import public_card
    from app.services.updates import build_update

    link = CompanyInterest(
        ticker="NVDA",
        interest="gaming",
        why_line="You picked Gaming — NVIDIA makes the graphics chips inside many gaming PCs.",
    )
    naive = datetime(2026, 11, 4, 4, 30)
    aware = datetime(2026, 11, 4, 4, 30, tzinfo=timezone.utc)
    assert aware.tzinfo is not None
    for quote_at in (naive, aware):
        company = Company(
            ticker="NVDA",
            company_name="NVIDIA Corporation",
            short_name="NVIDIA",
            current_price=210.5,
            price_change_percent=1.26,
            latest_quote_at=quote_at,
        )
        card = public_card(company, link)
        assert card["price_available"] is True
        assert card["current_price"] == 210.5
        assert card["price_change_percent"] == 1.26
        update = build_update(company)
        assert update is not None
        assert update["lines"] == [PRICE_LINE]

    # Saving an aware timestamp still shows on the card and the match.
    user_id = _onboard(client)
    _set_company(
        "NVDA",
        current_price=210.5,
        price_change_percent=1.26,
        latest_quote_at=aware,
    )
    card = _card(client, user_id)
    assert card["price_available"] is True
    assert card["current_price"] == 210.5
    assert card["price_change_percent"] == 1.26
    match = _match_after_like(client, user_id)
    assert match["current_price"] == card["current_price"]
    assert match["price_change_percent"] == card["price_change_percent"]
    assert match["price_available"] is True
    for key, value in card.items():
        assert match[key] == value
    updates = client.get("/updates", params={"user_id": user_id})
    assert updates.status_code == 200, updates.text
    assert updates.json()["updates"] == [
        {"ticker": "NVDA", "lines": [PRICE_LINE], "news_url": None}
    ]


def test_valid_quote_leaves_the_rest_of_the_card_unchanged(client):
    user_id = _onboard(client)
    before = _card(client, user_id)
    _set_company(
        "NVDA",
        current_price=210.5,
        price_change_percent=1.26,
        latest_quote_at=QUOTE,
    )
    after = _card(client, user_id)
    expected = dict(before)
    expected["current_price"] = 210.5
    expected["price_change_percent"] = 1.26
    expected["price_available"] = True
    assert after == expected

    match = _match_after_like(client, user_id)
    assert match["current_price"] == 210.5
    assert match["price_change_percent"] == 1.26
    assert match["price_available"] is True
    for key, value in after.items():
        assert match[key] == value

    updates = client.get("/updates", params={"user_id": user_id})
    assert updates.status_code == 200, updates.text
    assert updates.json()["updates"] == [
        {"ticker": "NVDA", "lines": [PRICE_LINE], "news_url": None}
    ]
