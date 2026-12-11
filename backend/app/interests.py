"""Canonical interests. Slugs are stored. Labels are shown. Order is fixed."""

from __future__ import annotations

INTERESTS: tuple[tuple[str, str], ...] = (
    ("gaming", "Gaming"),
    ("travel", "Travel"),
    ("music", "Music"),
    ("automobile", "Automobile"),
    ("food_drink", "Food & Drink"),
    ("tech_ai", "Tech & AI"),
    ("retail_apparel", "Retail & Apparel"),
    ("sports_fitness", "Sports & Fitness"),
    ("streaming_media", "Streaming & Media"),
    ("health_wellness", "Health & Wellness"),
)

ALLOWED_INTERESTS = tuple(slug for slug, _label in INTERESTS)
INTEREST_LABELS = tuple(label for _slug, label in INTERESTS)

_LABEL_BY_SLUG = {slug: label for slug, label in INTERESTS}
_SLUG_BY_LABEL = {label.casefold(): slug for slug, label in INTERESTS}


def label_for_interest(raw: str) -> str | None:
    """Display label for a canonical slug or label. None when it is unknown."""
    key = raw.strip().casefold()
    if not key:
        return None
    slug = _SLUG_BY_LABEL.get(key)
    if slug is None and key in _LABEL_BY_SLUG:
        slug = key
    if slug is None:
        return None
    return _LABEL_BY_SLUG[slug]


def slug_for_label(label: str) -> str:
    """Stored slug for a display label from label_for_interest."""
    for slug, name in INTERESTS:
        if name == label:
            return slug
    raise ValueError(label)
