"""Canonical interest pills. Slugs are stored. Labels are shown. Order is fixed.

The 10 groups use the same slugs as the legacy categories in app.interests.
A pill slug is never a legacy category slug.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.interests import ALLOWED_INTERESTS, INTERESTS, label_for_interest


@dataclass(frozen=True)
class InterestPill:
    slug: str
    label: str
    emoji: str
    group: str


@dataclass(frozen=True)
class InterestGroup:
    slug: str
    label: str
    legacy_label: str
    emoji: str
    pills: tuple[InterestPill, ...]


def _pills(group: str, rows: tuple[tuple[str, str, str], ...]) -> tuple[InterestPill, ...]:
    return tuple(InterestPill(slug=slug, label=label, emoji=emoji, group=group) for slug, label, emoji in rows)


INTEREST_GROUPS: tuple[InterestGroup, ...] = (
    InterestGroup(
        slug="gaming",
        label="Gaming & Play",
        legacy_label="Gaming",
        emoji="🎮",
        pills=_pills(
            "gaming",
            (
                ("console_pc_gaming", "Console & PC Gaming", "🕹️"),
                ("mobile_roblox", "Mobile & Roblox", "📱"),
                ("esports_gear", "Esports & Gear", "🎧"),
                ("board_games_toys", "Board Games & Toys", "🎲"),
            ),
        ),
    ),
    InterestGroup(
        slug="travel",
        label="Travel & Adventure",
        legacy_label="Travel",
        emoji="✈️",
        pills=_pills(
            "travel",
            (
                ("airlines_flights", "Airlines & Flights", "🛫"),
                ("hotels_stays", "Hotels & Stays", "🏨"),
                ("cruises_resorts", "Cruises & Resorts", "🚢"),
                ("theme_parks", "Theme Parks", "🎢"),
            ),
        ),
    ),
    InterestGroup(
        slug="music",
        label="Music & Audio",
        legacy_label="Music",
        emoji="🎵",
        pills=_pills(
            "music",
            (
                ("streaming_music", "Streaming Music", "🎶"),
                ("concerts_live", "Concerts & Live Events", "🎤"),
                ("headphones_audio", "Headphones & Audio", "🎧"),
                ("instruments_gear", "Instruments & Gear", "🎸"),
            ),
        ),
    ),
    InterestGroup(
        slug="automobile",
        label="Cars & Mobility",
        legacy_label="Automobile",
        emoji="🚗",
        pills=_pills(
            "automobile",
            (
                ("electric_vehicles", "Electric Vehicles", "⚡"),
                ("classic_sports_cars", "Classic & Sports Cars", "🏎️"),
                ("rideshare_delivery", "Rideshare & Delivery", "🛵"),
                ("auto_parts_diy", "Auto Parts & DIY", "🔧"),
            ),
        ),
    ),
    InterestGroup(
        slug="food_drink",
        label="Food & Drink",
        legacy_label="Food & Drink",
        emoji="🍔",
        pills=_pills(
            "food_drink",
            (
                ("coffee_cafes", "Coffee & Cafes", "☕"),
                ("fast_casual_dining", "Fast Casual & Dining", "🌮"),
                ("energy_cold_drinks", "Energy & Cold Drinks", "🥤"),
                ("snacks_groceries", "Snacks & Groceries", "🛒"),
            ),
        ),
    ),
    InterestGroup(
        slug="tech_ai",
        label="Tech & Future",
        legacy_label="Tech & AI",
        emoji="🤖",
        pills=_pills(
            "tech_ai",
            (
                ("ai_chips", "AI & Chips", "🧠"),
                ("smartphones_gadgets", "Smartphones & Gadgets", "📲"),
                ("cloud_cybersecurity", "Cloud & Cybersecurity", "☁️"),
                ("space_defense", "Space & Defense", "🚀"),
            ),
        ),
    ),
    InterestGroup(
        slug="retail_apparel",
        label="Style & Shopping",
        legacy_label="Retail & Apparel",
        emoji="🛍️",
        pills=_pills(
            "retail_apparel",
            (
                ("sneakers_streetwear", "Sneakers & Streetwear", "👟"),
                ("everyday_fashion", "Everyday Fashion", "👕"),
                ("beauty_skincare", "Beauty & Skincare", "✨"),
                ("home_diy", "Home & DIY", "🏠"),
            ),
        ),
    ),
    InterestGroup(
        slug="sports_fitness",
        label="Sports & Fitness",
        legacy_label="Sports & Fitness",
        emoji="🏃",
        pills=_pills(
            "sports_fitness",
            (
                ("running_gym", "Running & Gym", "🏋️"),
                ("outdoor_camping", "Outdoor & Camping", "🏕️"),
                ("pro_sports_leagues", "Pro Sports & Leagues", "🏟️"),
                ("wearables_trackers", "Wearables & Trackers", "⌚"),
            ),
        ),
    ),
    InterestGroup(
        slug="streaming_media",
        label="TV, Film & Social",
        legacy_label="Streaming & Media",
        emoji="🎬",
        pills=_pills(
            "streaming_media",
            (
                ("movies_streaming", "Movies & Streaming", "🍿"),
                ("social_dating_apps", "Social & Dating Apps", "💬"),
                ("news_podcasts", "News & Podcasts", "🎙️"),
                ("learning_languages", "Learning & Languages", "📚"),
            ),
        ),
    ),
    InterestGroup(
        slug="health_wellness",
        label="Life, Money & Health",
        legacy_label="Health & Wellness",
        emoji="💚",
        pills=_pills(
            "health_wellness",
            (
                ("health_wellness_care", "Health & Wellness", "🩺"),
                ("pets_family", "Pets & Family", "🐾"),
                ("money_fintech", "Money & Fintech", "💳"),
                ("clean_energy_solar", "Clean Energy & Solar", "☀️"),
            ),
        ),
    ),
)

ALLOWED_PILLS: tuple[str, ...] = tuple(pill.slug for group in INTEREST_GROUPS for pill in group.pills)
PILL_BY_SLUG: dict[str, InterestPill] = {pill.slug: pill for group in INTEREST_GROUPS for pill in group.pills}
GROUP_BY_SLUG: dict[str, str] = {pill.slug: pill.group for pill in PILL_BY_SLUG.values()}
PILLS_BY_GROUP: dict[str, tuple[str, ...]] = {
    group.slug: tuple(pill.slug for pill in group.pills) for group in INTEREST_GROUPS
}
GROUP_BY_GROUP_SLUG: dict[str, InterestGroup] = {group.slug: group for group in INTEREST_GROUPS}

_LEGACY_SLUGS = set(ALLOWED_INTERESTS)
_PILL_SLUGS = set(ALLOWED_PILLS)
_LABEL_TO_PILL = {pill.label.casefold(): pill.slug for pill in PILL_BY_SLUG.values()}


def _check_catalog() -> None:
    if tuple(group.slug for group in INTEREST_GROUPS) != tuple(ALLOWED_INTERESTS):
        raise RuntimeError("interest pill groups must follow the legacy category order")
    legacy_labels = dict(INTERESTS)
    seen: set[str] = set()
    for group in INTEREST_GROUPS:
        if legacy_labels.get(group.slug) != group.legacy_label:
            raise RuntimeError("pill group legacy label drifted from interests.py")
        if len(group.pills) != 4:
            raise RuntimeError("each interest group has four pills")
        for pill in group.pills:
            if pill.slug in seen or pill.slug in _LEGACY_SLUGS:
                raise RuntimeError("pill slugs must be unique and distinct from categories")
            if len(pill.slug) > 32:
                raise RuntimeError("pill slug must fit String(32)")
            seen.add(pill.slug)
    if len(ALLOWED_PILLS) != 40:
        raise RuntimeError("the catalog has 40 pills")


_check_catalog()


def _key(raw: object) -> str:
    return str(raw).strip().lower()


def is_valid_interest_or_pill(raw: object) -> bool:
    """True for a legacy category slug or one of the 40 pill slugs."""
    key = _key(raw)
    if not key:
        return False
    return key in _LEGACY_SLUGS or key in _PILL_SLUGS


def canonical_pills(raw_pills) -> list[str]:
    """Valid pill slugs in catalog order."""
    wanted = {_key(raw) for raw in raw_pills}
    return [slug for slug in ALLOWED_PILLS if slug in wanted]


def canonical_stored(raw_interests) -> list[str]:
    """Legacy slugs, then pill slugs, each in catalog order."""
    wanted = {_key(raw) for raw in raw_interests}
    ordered = [slug for slug in ALLOWED_INTERESTS if slug in wanted]
    ordered.extend(slug for slug in ALLOWED_PILLS if slug in wanted)
    return ordered


def expand_user_interests_to_pills(raw_interests) -> list[str]:
    """Canonical pill slugs for a saved mix of legacy categories and pills.

    A legacy category expands to its four pills. An explicit pill stays.
    Duplicates collapse. Unknown values are ignored.
    """
    wanted: set[str] = set()
    for raw in raw_interests:
        key = _key(raw)
        if key in PILLS_BY_GROUP:
            wanted.update(PILLS_BY_GROUP[key])
        elif key in _PILL_SLUGS:
            wanted.add(key)
    return [slug for slug in ALLOWED_PILLS if slug in wanted]


def format_pill_why_line(matched_pill_slugs) -> str:
    """One line for the pills that actually matched, in catalog order."""
    ordered = canonical_pills(matched_pill_slugs)
    labels = [PILL_BY_SLUG[slug].label for slug in ordered]
    if len(labels) == 1:
        return f"You picked {labels[0]}"
    if len(labels) == 2:
        return f"Matches your interest in {labels[0]} & {labels[1]}"
    if len(labels) >= 3:
        extra = len(labels) - 2
        return f"Matches your interest in {labels[0]}, {labels[1]} & {extra} more"
    return ""


def pill_slug_from_text(raw: object) -> str | None:
    """Pill slug for a slug or display label. None when it is blank or unknown."""
    if raw is None:
        return None
    key = str(raw).strip().casefold()
    if not key:
        return None
    if key in PILL_BY_SLUG:
        return key
    return _LABEL_TO_PILL.get(key)


def legacy_labels_for_saved(raw_interests) -> list[str]:
    """Parent-group display labels for saved categories and pills, catalog order."""
    groups: set[str] = set()
    for raw in raw_interests:
        key = _key(raw)
        if key in PILLS_BY_GROUP:
            groups.add(key)
        elif key in GROUP_BY_SLUG:
            groups.add(GROUP_BY_SLUG[key])
    return [label for slug, label in INTERESTS if slug in groups]


def match_details(
    stored,
    company_interest_slugs,
    company_pills,
    why_by_interest: dict[str, str] | None = None,
) -> dict | None:
    """How one company matches a saved mix of categories and pills.

    None when nothing matches. Otherwise:
    score_interest is the legacy slug used for ranking.
    card_interest is that slug for a legacy match, or the legacy display
    label of the first explicit pill's group when the user only picked pills.
    why_line is the pill line when an explicit pill hit, otherwise the
    curated company_interests line.
    """
    saved = {_key(raw) for raw in stored}
    legacy = [slug for slug in ALLOWED_INTERESTS if slug in saved]
    explicit = {slug for slug in ALLOWED_PILLS if slug in saved}
    pills = canonical_pills(company_pills)
    pill_set = set(pills)
    company_interests = {_key(raw) for raw in company_interest_slugs}
    legacy_hits = [slug for slug in legacy if slug in company_interests]
    expanded: set[str] = set()
    for group in legacy:
        expanded.update(PILLS_BY_GROUP[group])
    explicit_hits = [slug for slug in pills if slug in explicit]
    expanded_hits = [slug for slug in pills if slug in expanded]
    if not explicit_hits and not expanded_hits and not legacy_hits:
        return None

    reasons = dict(why_by_interest or {})
    if explicit_hits:
        group = GROUP_BY_SLUG[explicit_hits[0]]
        if legacy_hits:
            score_interest = legacy_hits[0]
            card_interest = legacy_hits[0]
        else:
            score_interest = group
            card_interest = label_for_interest(group) or group
        why_line = format_pill_why_line(explicit_hits)
        matched = explicit_hits
    elif legacy_hits:
        score_interest = legacy_hits[0]
        card_interest = legacy_hits[0]
        why_line = reasons.get(legacy_hits[0], "")
        matched = expanded_hits
    else:
        group = GROUP_BY_SLUG[expanded_hits[0]]
        score_interest = group
        card_interest = group
        why_line = ""
        for slug in ALLOWED_INTERESTS:
            if slug in reasons and reasons[slug]:
                why_line = reasons[slug]
                break
        if not why_line:
            why_line = format_pill_why_line(expanded_hits)
        matched = expanded_hits
    return {
        "score_interest": score_interest,
        "card_interest": card_interest,
        "why_line": why_line,
        "matched_pills": matched,
        "interest_pills": pills,
    }


def company_matches(stored, company_interest_slugs, company_pills) -> bool:
    """Same rule as the swipe deck: explicit pills, expanded groups, or legacy keys."""
    return match_details(stored, company_interest_slugs, company_pills, {}) is not None
