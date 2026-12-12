"""Feed order after stronger ranking. Cold start interleaves two interests.

because_liked still falls back to a same-interest like when the user picked
two or more interests and no liked company shares the card's sub_theme.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


def _interest_tickers(interest: str) -> set[str]:
    from app.interest_pills import GROUP_BY_SLUG

    path = Path(__file__).resolve().parents[1] / "app" / "seed" / "seed_companies.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    found = set()
    for row in payload["companies"]:
        legacy = any(item.get("interest") == interest for item in row.get("interests") or [])
        via_pill = any(GROUP_BY_SLUG.get(str(pill)) == interest for pill in row.get("interest_pills") or [])
        if legacy or via_pill:
            found.add(row["ticker"])
    return found


GAMING = _interest_tickers("gaming")
TRAVEL = _interest_tickers("travel")
MUSIC = _interest_tickers("music")
AUTO = _interest_tickers("automobile")

SONY_WHY = "You picked Gaming — Sony makes PlayStation consoles and many of the games people play on them."


def _onboard(client, interests):
    response = client.post("/onboarding", json={"interests": interests})
    assert response.status_code == 200, response.text
    return response.json()["user_id"]


def _cards(client, user_id, limit=50):
    response = client.get("/cards", params={"user_id": user_id, "limit": limit})
    assert response.status_code == 200, response.text
    return response.json()["cards"]


def _add_company(ticker, name, interests):
    from app.db import SessionLocal
    from app.models import Company, CompanyInterest

    session = SessionLocal()
    session.add(
        Company(
            ticker=ticker,
            company_name=name,
            short_description="Used only in tests.",
            quarterly_summary="A quiet quarter.",
            last_quarter_date="2026-03-31",
            status="active",
        )
    )
    session.flush()
    for interest in interests:
        session.add(
            CompanyInterest(
                ticker=ticker,
                interest=interest,
                why_line=f"WHY-{ticker}-{interest}",
            )
        )
    session.commit()
    session.close()


def _add_interest(ticker, interest):
    from app.db import SessionLocal
    from app.models import CompanyInterest

    session = SessionLocal()
    session.add(
        CompanyInterest(
            ticker=ticker,
            interest=interest,
            why_line=f"WHY-{ticker}-{interest}",
        )
    )
    session.commit()
    session.close()


def _keep_active(tickers: set[str]) -> None:
    """Hide the rest of the catalog so a 50-card page still includes these tickers."""
    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    for company in session.query(Company).all():
        if company.ticker not in tickers:
            company.status = "inactive"
    session.commit()
    session.close()


def _stamp_like(user_id, ticker, when):
    from app.db import SessionLocal
    from app.models import Like

    session = SessionLocal()
    row = session.get(Like, (user_id, ticker))
    assert row is not None
    row.created_at = when
    session.commit()
    session.close()


def _assert_no_consecutive_while_another_remains(cards):
    interests = [card["interest"] for card in cards]
    for index in range(1, len(interests)):
        if interests[index] != interests[index - 1]:
            continue
        assert set(interests[index - 1 :]) == {interests[index]}


def test_no_likes_interleaves_two_interests(client):
    user_id = _onboard(client, ["gaming", "travel"])
    other = _onboard(client, ["gaming", "travel"])
    first = _cards(client, user_id)
    second = _cards(client, user_id)
    tickers = [card["ticker"] for card in first]
    assert set(tickers) == GAMING | TRAVEL
    assert len(tickers) == len(set(tickers))
    _assert_no_consecutive_while_another_remains(first)
    assert tickers == [card["ticker"] for card in second]
    assert first == second
    assert tickers != [card["ticker"] for card in _cards(client, other)]
    for card in first:
        assert card["because_liked"] is None
        assert card["interest"] in {"gaming", "travel"}


def test_liked_and_disliked_never_return_and_shared_tags_rank_higher(client):
    user_id = _onboard(client, ["gaming", "travel"])
    liked = client.post("/like", json={"user_id": user_id, "ticker": "NVDA"})
    assert liked.status_code == 200
    disliked = client.post("/dislike", json={"user_id": user_id, "ticker": "AMD"})
    assert disliked.status_code == 200

    cards = _cards(client, user_id)
    tickers = [card["ticker"] for card in cards]
    assert set(tickers) == (GAMING | TRAVEL) - {"NVDA", "AMD"}
    assert len(tickers) == len(set(tickers))
    assert "NVDA" not in tickers
    assert "AMD" not in tickers
    _assert_no_consecutive_while_another_remains(cards)
    # Two interests and a positive Gaming affinity. No remaining card shares
    # NVIDIA's sub_theme, so the same-interest fallback still names NVIDIA.
    for card in cards:
        if card["ticker"] in GAMING:
            assert card["because_liked"] == "NVIDIA"
        else:
            assert card["because_liked"] is None
    assert _cards(client, user_id) == cards


def test_one_interest_names_the_same_sub_theme_only(client):
    user_id = _onboard(client, ["Gaming"])
    liked = client.post("/like", json={"user_id": user_id, "ticker": "NVDA"})
    assert liked.status_code == 200

    cards = _cards(client, user_id)
    amd = next(card for card in cards if card["ticker"] == "AMD")
    assert amd["interest"] == "gaming"
    assert amd["why_line"].startswith("You picked Gaming")
    # AMD shares gaming_chips with NVIDIA. Other Gaming sub_themes stay blank.
    assert amd["because_liked"] == "NVIDIA"
    for card in cards:
        if card["ticker"] != "AMD":
            assert card["because_liked"] is None
    tickers = [card["ticker"] for card in cards]
    assert tickers[0] == "AMD"
    assert set(tickers) == GAMING - {"NVDA"}
    assert "NVDA" not in {card["ticker"] for card in cards}


def test_extra_shared_tag_does_not_bridge_a_different_sub_theme(client):
    # Music is not an interest this user picked. It must not pull Sony ahead
    # or stamp because_liked onto a different Gaming sub_theme.
    _add_interest("NVDA", "music")
    _add_interest("SONY", "music")

    user_id = _onboard(client, ["gaming"])
    liked = client.post("/like", json={"user_id": user_id, "ticker": "NVDA"})
    assert liked.status_code == 200

    cards = _cards(client, user_id)
    tickers = [card["ticker"] for card in cards]
    assert tickers[0] == "AMD"
    assert set(tickers) == GAMING - {"NVDA"}
    assert set(tickers[1:]) == GAMING - {"NVDA", "AMD"}
    assert "NVDA" not in tickers

    amd = cards[0]
    assert amd["interest"] == "gaming"
    assert amd["because_liked"] == "NVIDIA"

    sony = next(card for card in cards if card["ticker"] == "SONY")
    assert sony["interest"] == "gaming"
    assert sony["why_line"] == SONY_WHY
    assert sony["because_liked"] is None

    top = _cards(client, user_id, limit=1)
    assert [card["ticker"] for card in top] == ["AMD"]
    assert top[0]["because_liked"] == "NVIDIA"

    hidden = client.post("/dislike", json={"user_id": user_id, "ticker": "SONY"})
    assert hidden.status_code == 200
    after = [card["ticker"] for card in _cards(client, user_id)]
    assert "SONY" not in after
    assert "NVDA" not in after
    # Passing on Sony drops every other gaming_platforms name to the end.
    from app.db import SessionLocal
    from app.models import Company

    session = SessionLocal()
    demoted = {
        row.ticker
        for row in session.query(Company).filter(Company.sub_theme == "gaming_platforms")
        if row.ticker != "SONY"
    }
    session.close()
    assert after[0] == "AMD"
    assert set(after[-len(demoted) :]) == demoted
    assert set(after[1 : -len(demoted)]) == set(after) - {"AMD"} - demoted


def test_because_liked_tie_breaks_are_deterministic(client):
    _add_company("CARD", "Card Co", ["gaming", "music", "travel", "automobile"])
    _add_company("BIGL", "Big Overlap Co", ["music", "travel", "automobile"])
    _add_company("AAAA", "Alpha Tie Co", ["travel"])
    _add_company("ZZZZ", "Zulu Tie Co", ["travel"])
    _keep_active({"CARD", "BIGL", "AAAA", "ZZZZ", "BKNG", "SPOT"})

    user_id = _onboard(client, ["gaming", "music", "travel", "automobile"])
    assert client.post("/like", json={"user_id": user_id, "ticker": "BIGL"}).status_code == 200
    assert client.post("/like", json={"user_id": user_id, "ticker": "ZZZZ"}).status_code == 200
    _stamp_like(user_id, "BIGL", datetime(2026, 1, 1, 0, 0, 0))
    _stamp_like(user_id, "ZZZZ", datetime(2026, 6, 1, 0, 0, 0))

    cards = _cards(client, user_id)
    assert cards == _cards(client, user_id)
    tickers = [card["ticker"] for card in cards]
    assert "BIGL" not in tickers
    assert "ZZZZ" not in tickers
    card = next(item for item in cards if item["ticker"] == "CARD")
    assert card["interest"] == "gaming"
    assert card["why_line"] == "WHY-CARD-gaming"
    # Neither like is in Gaming, so this card's interest affinity is 0.
    assert card["because_liked"] is None
    booking = next(item for item in cards if item["ticker"] == "BKNG")
    assert booking["interest"] == "travel"
    # Booking has no sub_theme match. Both likes share Travel. ZZZZ was later.
    assert booking["because_liked"] == "Zulu Tie Co"
    spotify = next(item for item in cards if item["ticker"] == "SPOT")
    assert spotify["because_liked"] == "Big Overlap Co"

    # Same other-tag count: the later like wins, even when its ticker comes later.
    assert client.post("/dislike", json={"user_id": user_id, "ticker": "BIGL"}).status_code == 200
    assert client.post("/like", json={"user_id": user_id, "ticker": "AAAA"}).status_code == 200
    _stamp_like(user_id, "AAAA", datetime(2026, 1, 1, 0, 0, 0))
    _stamp_like(user_id, "ZZZZ", datetime(2026, 6, 1, 0, 0, 0))
    later = next(item for item in _cards(client, user_id) if item["ticker"] == "CARD")
    assert later["because_liked"] is None
    booking = next(item for item in _cards(client, user_id) if item["ticker"] == "BKNG")
    assert booking["because_liked"] == "Zulu Tie Co"
    assert "AAAA" not in {item["ticker"] for item in _cards(client, user_id)}
    assert "ZZZZ" not in {item["ticker"] for item in _cards(client, user_id)}
    assert "BIGL" not in {item["ticker"] for item in _cards(client, user_id)}

    # Same count and the same Like.created_at: ticker A to Z.
    same = datetime(2026, 3, 1, 12, 0, 0)
    _stamp_like(user_id, "AAAA", same)
    _stamp_like(user_id, "ZZZZ", same)
    tied = _cards(client, user_id)
    assert tied == _cards(client, user_id)
    card = next(item for item in tied if item["ticker"] == "CARD")
    assert card["because_liked"] is None
    booking = next(item for item in tied if item["ticker"] == "BKNG")
    assert booking["because_liked"] == "Alpha Tie Co"


def test_all_four_interests_names_sony_on_the_amd_card(client):
    _keep_active({"AMD", "BKNG", "SONY"})
    user_id = _onboard(client, ["gaming", "travel", "music", "automobile"])
    liked = client.post("/like", json={"user_id": user_id, "ticker": "SONY"})
    assert liked.status_code == 200

    cards = _cards(client, user_id)
    amd = next(card for card in cards if card["ticker"] == "AMD")
    assert amd["interest"] == "gaming"
    assert amd["why_line"].startswith("You picked Gaming")
    assert amd["because_liked"] == "Sony"
    assert "SONY" not in {card["ticker"] for card in cards}
    travel = next(card for card in cards if card["ticker"] == "BKNG")
    assert travel["because_liked"] is None
