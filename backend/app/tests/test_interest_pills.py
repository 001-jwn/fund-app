"""Interest pills: catalog, onboarding, cards, swipes, matches, collections, seed."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.errors import PICK_ONE_INTEREST, UNKNOWN_INTEREST, USER_NOT_FOUND
from app.interest_pills import (
    ALLOWED_PILLS,
    GROUP_BY_SLUG,
    INTEREST_GROUPS,
    PILLS_BY_GROUP,
    company_matches,
    expand_user_interests_to_pills,
    format_pill_why_line,
    is_valid_interest_or_pill,
    legacy_labels_for_saved,
    match_details,
)

NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 11, 13, 18, 30, tzinfo=NY)


def test_catalog_is_ten_groups_and_forty_pills():
    assert [group.slug for group in INTEREST_GROUPS] == [
        "gaming",
        "travel",
        "music",
        "automobile",
        "food_drink",
        "tech_ai",
        "retail_apparel",
        "sports_fitness",
        "streaming_media",
        "health_wellness",
    ]
    assert len(ALLOWED_PILLS) == 40
    assert len(set(ALLOWED_PILLS)) == 40
    assert all(len(slug) <= 32 for slug in ALLOWED_PILLS)
    assert max(len(slug) for slug in ALLOWED_PILLS) <= 20
    assert GROUP_BY_SLUG["coffee_cafes"] == "food_drink"
    assert PILLS_BY_GROUP["gaming"] == (
        "console_pc_gaming",
        "mobile_roblox",
        "esports_gear",
        "board_games_toys",
    )


def test_helpers_expand_validate_and_format_why_lines():
    assert is_valid_interest_or_pill(" Gaming ")
    assert is_valid_interest_or_pill("coffee_cafes")
    assert not is_valid_interest_or_pill("crypto")
    assert not is_valid_interest_or_pill("   ")
    assert not is_valid_interest_or_pill("Food & Drink")

    expanded = expand_user_interests_to_pills(
        ["coffee_cafes", "gaming", "console_pc_gaming", "nope"]
    )
    assert expanded == [
        "console_pc_gaming",
        "mobile_roblox",
        "esports_gear",
        "board_games_toys",
        "coffee_cafes",
    ]
    assert legacy_labels_for_saved(["running_gym", "coffee_cafes", "gaming"]) == [
        "Gaming",
        "Food & Drink",
        "Sports & Fitness",
    ]
    assert format_pill_why_line(["coffee_cafes"]) == "You picked Coffee & Cafes"
    assert format_pill_why_line(["fast_casual_dining", "coffee_cafes"]) == (
        "Matches your interest in Coffee & Cafes & Fast Casual & Dining"
    )
    assert format_pill_why_line(
        ["running_gym", "everyday_fashion", "sneakers_streetwear"]
    ) == "Matches your interest in Sneakers & Streetwear, Everyday Fashion & 1 more"

    explicit = match_details(
        ["coffee_cafes"],
        ["food_drink"],
        ["fast_casual_dining", "coffee_cafes"],
        {"food_drink": "CURATED"},
    )
    assert explicit["card_interest"] == "Food & Drink"
    assert explicit["why_line"] == "You picked Coffee & Cafes"
    assert explicit["matched_pills"] == ["coffee_cafes"]
    assert explicit["score_interest"] == "food_drink"

    legacy = match_details(
        ["gaming"],
        ["gaming"],
        ["console_pc_gaming", "ai_chips"],
        {"gaming": "CURATED-GAMING"},
    )
    assert legacy["card_interest"] == "gaming"
    assert legacy["why_line"] == "CURATED-GAMING"
    assert legacy["matched_pills"] == ["console_pc_gaming"]
    assert legacy["interest_pills"] == ["console_pc_gaming", "ai_chips"]

    expanded_only = match_details(
        ["travel"],
        ["streaming_media"],
        ["theme_parks", "movies_streaming"],
        {"streaming_media": "CURATED-STREAM"},
    )
    assert expanded_only["card_interest"] == "travel"
    assert expanded_only["why_line"] == "CURATED-STREAM"
    assert expanded_only["matched_pills"] == ["theme_parks"]
    assert company_matches(["gaming"], ["streaming_media"], ["theme_parks"]) is False
    assert company_matches(["travel"], ["streaming_media"], ["theme_parks"]) is True


def test_pill_table_ddl_is_portable_and_init_db_creates_it(client):
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable

    from app.db import ENGINE, inspect
    from app.models import CompanyInterestPill

    ddl = str(CreateTable(CompanyInterestPill.__table__).compile(dialect=postgresql.dialect()))
    folded = " ".join(ddl.lower().split())
    assert "create table company_interest_pills" in folded
    assert "ticker varchar(32)" in folded
    assert "pill varchar(32)" in folded
    assert "primary key (ticker, pill)" in folded
    assert "json" not in folded
    assert "datetime" not in folded
    assert inspect(ENGINE).has_table("company_interest_pills")
    assert client.get("/health").status_code == 200


def _onboard(client, interests):
    response = client.post("/onboarding", json={"interests": interests})
    assert response.status_code == 200, response.text
    return response.json()


def test_pills_catalog_counts_live_curated_stocks(client):
    response = client.get("/interests/pills")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_pills"] == 40
    assert body["total_curated_stocks"] == 160
    assert [group["slug"] for group in body["groups"]] == [group.slug for group in INTEREST_GROUPS]
    pills = [pill for group in body["groups"] for pill in group["pills"]]
    assert [pill["slug"] for pill in pills] == list(ALLOWED_PILLS)
    assert all(pill["stock_count"] >= 0 for pill in pills)
    by_slug = {pill["slug"]: pill for pill in pills}
    assert by_slug["coffee_cafes"]["label"] == "Coffee & Cafes"
    assert by_slug["coffee_cafes"]["emoji"] == "☕"
    assert by_slug["coffee_cafes"]["group"] == "food_drink"
    assert by_slug["coffee_cafes"]["stock_count"] >= 1
    assert by_slug["theme_parks"]["stock_count"] == 2
    assert by_slug["electric_vehicles"]["stock_count"] >= 1
    assert body["groups"][0]["label"] == "Gaming & Play"
    assert body["groups"][0]["legacy_label"] == "Gaming"
    assert body["groups"][0]["emoji"] == "🎮"


def test_onboarding_accepts_pills_legacy_and_mixed_and_rejects_bad_lists(client):
    pills_only = _onboard(client, [" Coffee_Cafes ", "fast_casual_dining", "coffee_cafes"])
    assert pills_only["interests"] == ["coffee_cafes", "fast_casual_dining"]

    legacy = _onboard(client, ["Gaming", "music", "music"])
    assert legacy["interests"] == ["gaming", "music"]

    mixed = _onboard(client, ["coffee_cafes", " Gaming ", "coffee_cafes"])
    assert mixed["interests"] == ["coffee_cafes", "gaming"]

    empty = client.post("/onboarding", json={"interests": []})
    assert empty.status_code == 400
    assert empty.json()["detail"] == PICK_ONE_INTEREST

    blank = client.post("/onboarding", json={"interests": ["   "]})
    assert blank.status_code == 400
    assert blank.json()["detail"] == UNKNOWN_INTEREST

    unknown = client.post("/onboarding", json={"interests": ["crypto"]})
    assert unknown.status_code == 400
    assert unknown.json()["detail"] == UNKNOWN_INTEREST


def test_get_and_put_user_interests(client):
    created = _onboard(client, ["coffee_cafes", "gaming"])
    user_id = created["user_id"]
    fetched = client.get(f"/users/{user_id}/interests")
    assert fetched.status_code == 200, fetched.text
    body = fetched.json()
    assert body["user_id"] == user_id
    assert body["interests"] == ["gaming", "coffee_cafes"]
    assert body["resolved_pills"] == [
        "console_pc_gaming",
        "mobile_roblox",
        "esports_gear",
        "board_games_toys",
        "coffee_cafes",
    ]

    replaced = client.put(
        f"/users/{user_id}/interests",
        json={"interests": ["running_gym", "sneakers_streetwear", "running_gym"]},
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["interests"] == ["sneakers_streetwear", "running_gym"]
    assert replaced.json()["resolved_pills"] == ["sneakers_streetwear", "running_gym"]

    missing = client.get("/users/nobody/interests")
    assert missing.status_code == 404
    assert missing.json()["detail"] == USER_NOT_FOUND

    missing_put = client.put("/users/nobody/interests", json={"interests": ["gaming"]})
    assert missing_put.status_code == 404
    assert missing_put.json()["detail"] == USER_NOT_FOUND

    empty = client.put(f"/users/{user_id}/interests", json={"interests": []})
    assert empty.status_code == 400
    assert empty.json()["detail"] == PICK_ONE_INTEREST

    unknown = client.put(f"/users/{user_id}/interests", json={"interests": ["crypto"]})
    assert unknown.status_code == 400
    assert unknown.json()["detail"] == UNKNOWN_INTEREST
    # A rejected replace leaves the previous pills in place.
    assert client.get(f"/users/{user_id}/interests").json()["interests"] == [
        "sneakers_streetwear",
        "running_gym",
    ]


def _cards(client, user_id, limit=50):
    response = client.get("/cards", params={"user_id": user_id, "limit": limit})
    assert response.status_code == 200, response.text
    return response.json()["cards"]


def test_cards_match_pills_and_keep_legacy_why_lines(client):
    one = _onboard(client, ["coffee_cafes"])["user_id"]
    one_cards = {card["ticker"]: card for card in _cards(client, one)}
    assert set(one_cards) == {"SBUX", "KDP"}
    sbux = one_cards["SBUX"]
    assert sbux["interest"] == "Food & Drink"
    assert sbux["why_line"] == "You picked Coffee & Cafes"
    assert sbux["matched_pills"] == ["coffee_cafes"]
    assert sbux["interest_pills"] == ["coffee_cafes", "fast_casual_dining"]

    two = _onboard(client, ["fast_casual_dining", "coffee_cafes"])["user_id"]
    sbux = next(card for card in _cards(client, two) if card["ticker"] == "SBUX")
    assert sbux["matched_pills"] == ["coffee_cafes", "fast_casual_dining"]
    assert sbux["why_line"] == "Matches your interest in Coffee & Cafes & Fast Casual & Dining"

    three = _onboard(client, ["running_gym", "everyday_fashion", "sneakers_streetwear"])["user_id"]
    nke = next(card for card in _cards(client, three) if card["ticker"] == "NKE")
    assert nke["interest"] == "Retail & Apparel"
    assert nke["matched_pills"] == ["sneakers_streetwear", "everyday_fashion", "running_gym"]
    assert nke["interest_pills"] == ["sneakers_streetwear", "everyday_fashion", "running_gym"]
    assert nke["why_line"] == "Matches your interest in Sneakers & Streetwear, Everyday Fashion & 1 more"

    gaming = _onboard(client, ["gaming"])["user_id"]
    nvidia = next(card for card in _cards(client, gaming) if card["ticker"] == "NVDA")
    assert nvidia["interest"] == "gaming"
    assert nvidia["why_line"] == (
        "You picked Gaming — NVIDIA makes the graphics chips inside many gaming PCs."
    )
    assert nvidia["matched_pills"] == ["console_pc_gaming", "esports_gear"]
    assert nvidia["interest_pills"] == ["console_pc_gaming", "esports_gear", "ai_chips"]
    assert "DIS" not in {card["ticker"] for card in _cards(client, gaming)}

    travel = _onboard(client, ["travel"])["user_id"]
    disney = next(card for card in _cards(client, travel) if card["ticker"] == "DIS")
    assert disney["interest"] == "travel"
    assert disney["matched_pills"] == ["theme_parks"]
    assert "theme_parks" in disney["interest_pills"]
    assert disney["why_line"].startswith("You picked Streaming")


def test_like_dislike_and_matches_carry_pills(client):
    user_id = _onboard(client, ["coffee_cafes", "fast_casual_dining"])["user_id"]
    liked = client.post("/like", json={"user_id": user_id, "ticker": "SBUX"})
    assert liked.status_code == 200, liked.text
    assert liked.json()["matched"] is True

    outside = client.post("/like", json={"user_id": user_id, "ticker": "NVDA"})
    assert outside.status_code == 400
    assert outside.json()["detail"] == "That company doesn't match the interests you picked."

    listed = client.get("/matches", params={"user_id": user_id})
    assert listed.status_code == 200, listed.text
    match = listed.json()["matches"][0]
    assert match["ticker"] == "SBUX"
    assert match["interest_pills"] == ["coffee_cafes", "fast_casual_dining"]
    assert match["matched_pills"] == ["coffee_cafes", "fast_casual_dining"]
    assert match["why_line"] == "Matches your interest in Coffee & Cafes & Fast Casual & Dining"

    disliked = client.post("/dislike", json={"user_id": user_id, "ticker": "SBUX"})
    assert disliked.status_code == 200, disliked.text
    assert client.get("/matches", params={"user_id": user_id}).json()["matches"] == []
    assert "SBUX" not in {card["ticker"] for card in _cards(client, user_id)}

    travel = _onboard(client, ["travel"])["user_id"]
    assert client.post("/like", json={"user_id": travel, "ticker": "DIS"}).status_code == 200
    gaming = _onboard(client, ["gaming"])["user_id"]
    blocked = client.post("/like", json={"user_id": gaming, "ticker": "DIS"})
    assert blocked.status_code == 400


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(timezone.utc).replace(tzinfo=None)


def _quote(session, ticker, when, price, pct):
    from app.models import Company

    company = session.get(Company, ticker)
    assert company is not None
    company.current_price = price
    company.price_change_percent = pct
    company.latest_quote_at = _naive(when)


def _arm_collections(monkeypatch):
    def _no_network(*_args, **_kwargs):
        raise AssertionError("network")

    monkeypatch.setattr("urllib.request.urlopen", _no_network)
    monkeypatch.setattr("app.routers.collections.finnhub_mode_label", lambda: "on")
    monkeypatch.setattr("app.services.collections.current_time", lambda: NOW)


def test_collections_filter_by_pill_and_map_pill_users_to_groups(client, monkeypatch):
    _arm_collections(monkeypatch)
    user_id = _onboard(client, ["gaming"])["user_id"]
    quoted = datetime(2026, 11, 13, 16, 0, tzinfo=NY)

    from app.db import SessionLocal

    session = SessionLocal()
    try:
        for ticker in ("SBUX", "KDP", "MCD", "NKE", "PLNT"):
            _quote(session, ticker, quoted, 20, 3.5)
        session.commit()
    finally:
        session.close()

    by_pill = client.get("/collections", params={"user_id": user_id, "pill": "coffee_cafes"})
    assert by_pill.status_code == 200, by_pill.text
    sections = by_pill.json()["sections"]
    assert [section["interest"] for section in sections] == ["Coffee & Cafes"]
    moving = next(item for item in sections[0]["collections"] if item["id"] == "moving")
    assert {item["ticker"] for item in moving["items"]} == {"SBUX", "KDP"}

    by_interest = client.get(
        "/collections",
        params={"user_id": user_id, "interest": " Coffee & Cafes "},
    )
    assert by_interest.status_code == 200, by_interest.text
    assert by_interest.json()["sections"][0]["interest"] == "Coffee & Cafes"
    interest_moving = next(
        item for item in by_interest.json()["sections"][0]["collections"] if item["id"] == "moving"
    )
    assert {row["ticker"] for row in interest_moving["items"]} == {"SBUX", "KDP"}

    by_slug = client.get("/collections", params={"user_id": user_id, "interest": "coffee_cafes"})
    assert by_slug.status_code == 200, by_slug.text
    assert by_slug.json()["sections"][0]["interest"] == "Coffee & Cafes"

    invalid = client.get("/collections", params={"user_id": user_id, "pill": "not_a_pill"})
    assert invalid.status_code == 400
    assert invalid.json()["detail"] == UNKNOWN_INTEREST

    monkeypatch.setattr("app.routers.collections.finnhub_mode_label", lambda: "off")
    offline = client.get("/collections", params={"user_id": user_id, "pill": "coffee_cafes"})
    assert offline.status_code == 200
    assert offline.json()["sections"] == []
    still_bad = client.get("/collections", params={"user_id": user_id, "pill": "not_a_pill"})
    assert still_bad.status_code == 400

    monkeypatch.setattr("app.routers.collections.finnhub_mode_label", lambda: "on")
    pill_user = _onboard(client, ["running_gym", "coffee_cafes"])["user_id"]
    default = client.get("/collections", params={"user_id": pill_user})
    assert default.status_code == 200, default.text
    assert [section["interest"] for section in default.json()["sections"]] == [
        "Food & Drink",
        "Sports & Fitness",
    ]
    food = next(section for section in default.json()["sections"] if section["interest"] == "Food & Drink")
    food_moving = next(item for item in food["collections"] if item["id"] == "moving")
    assert "MCD" in {item["ticker"] for item in food_moving["items"]}
    assert "SBUX" in {item["ticker"] for item in food_moving["items"]}


def test_seed_pills_reload_is_idempotent_and_drops_stale_rows(client):
    from app.db import SessionLocal
    from app.models import CompanyInterestPill
    from app.seed.load_seed import load_seed

    session = SessionLocal()
    try:
        first = {(row.ticker, row.pill) for row in session.query(CompanyInterestPill).all()}
        assert ("NKE", "sneakers_streetwear") in first
        assert ("NKE", "running_gym") in first
        assert ("NKE", "everyday_fashion") in first
        assert ("TSLA", "electric_vehicles") in first
        assert ("TSLA", "clean_energy_solar") in first
        assert ("TSLA", "ai_chips") in first
        assert ("DIS", "movies_streaming") in first
        assert ("DIS", "theme_parks") in first
        assert ("DIS", "pro_sports_leagues") in first
        assert ("SBUX", "coffee_cafes") in first
        assert ("SBUX", "fast_casual_dining") in first
        tickers = {ticker for ticker, _pill in first}
        assert len(tickers) == 160
        session.add(CompanyInterestPill(ticker="NKE", pill="ai_chips"))
        session.commit()
    finally:
        session.close()

    assert load_seed() == 160
    assert load_seed() == 160

    session = SessionLocal()
    try:
        second = {(row.ticker, row.pill) for row in session.query(CompanyInterestPill).all()}
    finally:
        session.close()
    assert second == first
    assert ("NKE", "ai_chips") not in second
