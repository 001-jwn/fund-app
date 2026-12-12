"""Brand search and cached UPC/EAN lookup.

Search reads the checked-in directory and the company table. When both return
nothing, a cached Finnhub lookup can resolve one US-listed company. That
lookup stays off in tests and when FUND_OFFLINE=1 unless the Finnhub HTTP
helper is replaced. Barcode lookup calls three public product databases only
after a cache miss, and only when live calls are allowed.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.db import utcnow
from app.errors import BAD_REQUEST, USER_NOT_FOUND
from app.interests import ALLOWED_INTERESTS
from app.models import (
    BarcodeCache,
    Company,
    CompanyInterest,
    DiscoverFinnhubCache,
    Like,
    User,
    UserInterest,
)
from app.services import finnhub as finnhub_mod
from app.services.cards import choose_interest_link, public_card

SEED_DIR = Path(__file__).resolve().parents[1] / "seed"
DIRECTORY_PATH = SEED_DIR / "brand_directory.json"
COPY_PATH = SEED_DIR / "discovery_copy.json"

USER_AGENT = "fun-d-app/1.0 (https://github.com/001-jwn/fund-app)"
TIMEOUT_SECONDS = 5.0
MIN_INTERVAL_SECONDS = 0.25
FOUND_TTL_SECONDS = 2_592_000
MISS_TTL_SECONDS = 86_400
MAX_RESPONSE_BYTES = 1_000_000

# Discover's Finnhub fallback. Search+profile stay for 7 days, quotes for
# 10 minutes, and a confirmed miss for 24 hours. Errors are not cached.
FINNHUB_TIMEOUT_SECONDS = 4.0
FINNHUB_PROFILE_TTL_SECONDS = 604_800
FINNHUB_QUOTE_TTL_SECONDS = 600
FINNHUB_MISS_TTL_SECONDS = 86_400
FINNHUB_BASE = "https://finnhub.io/api/v1"
_US_EQUITY_TYPES = frozenset({"Common Stock", "ADR", "REIT"})
_US_SYMBOL = re.compile(r"^[A-Z]{1,5}(\.[AB])?$")

# Exact brand/name, then alias, company name, ticker, parent.
# Prefix is +10 and a word or token-prefix match is +20.
_EXACT_BRAND = 0
_EXACT_ALIAS = 1
_EXACT_COMPANY = 2
_EXACT_TICKER = 4
_EXACT_PARENT = 5
_PREFIX = 10
_WORD = 20

_STATE_RANK = {"catalog_public": 0, "other_public": 1, "private": 2}
_OWNERSHIP = frozenset(_STATE_RANK)

_PROVIDERS = (
    (
        "openfoodfacts",
        "https://world.openfoodfacts.org/api/v2/product/{code}.json"
        "?fields=code,product_name,brands,brand_owner",
    ),
    (
        "openbeautyfacts",
        "https://world.openbeautyfacts.org/api/v2/product/{code}.json"
        "?fields=code,product_name,brands,brand_owner",
    ),
    (
        "openproductsfacts",
        "https://world.openproductsfacts.org/api/v2/product/{code}.json"
        "?fields=code,product_name,brands,brand_owner",
    ),
)

_APOSTROPHES = re.compile(r"['\u2019\u2018\u0060\u00b4]")
_PAREN_ID = re.compile(r"\s*\(\d+\)")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_BARCODE = re.compile(r"\d{8,14}")
_SUFFIXES = frozenset(
    {
        "inc",
        "corp",
        "corporation",
        "llc",
        "ltd",
        "co",
        "company",
        "stores",
        "group",
        "holdings",
    }
)

_pace_lock = threading.Lock()
_last_outbound_at = 0.0


class UpstreamError(Exception):
    """A timeout, transport error, or unusable payload. Not a confirmed miss."""


@dataclass(frozen=True)
class DirectoryEntry:
    brand: str
    aliases: tuple[str, ...]
    state: str
    ticker: str | None
    parent_name: str | None
    note: str | None
    logo_url: str | None
    index: int


@dataclass(frozen=True)
class Resolved:
    state: str
    brand_name: str
    matched_alias: str | None
    parent_name: str | None
    ticker: str | None
    directory_note: str | None
    logo_url: str | None = None


@dataclass(frozen=True)
class _UserView:
    interests: frozenset[str]
    liked: frozenset[str]


@dataclass(frozen=True)
class FetchResult:
    kind: str
    source: str | None = None
    product_name: str | None = None
    brands: str | None = None
    brand_owner: str | None = None


def normalize_name(text: str) -> str:
    """Lowercase, drop apostrophes, drop numeric parenthetical ids, collapse punctuation."""
    lowered = _APOSTROPHES.sub("", text.strip().lower())
    lowered = _PAREN_ID.sub(" ", lowered)
    lowered = _NON_ALNUM.sub(" ", lowered)
    return " ".join(lowered.split())


def strip_suffixes(normalized: str) -> str:
    """Drop trailing corporate suffixes. A one-word name is left as-is."""
    words = normalized.split()
    while len(words) > 1 and words[-1] in _SUFFIXES:
        words.pop()
    return " ".join(words)


def normalize_barcode(code: str) -> str | None:
    """Digits only, length 8 to 14, after spaces and hyphens are removed."""
    cleaned = re.sub(r"[\s-]+", "", (code or "").strip())
    if _BARCODE.fullmatch(cleaned):
        return cleaned
    return None


def _name_forms(text: str | None) -> list[str]:
    if not text:
        return []
    base = normalize_name(text)
    if not base:
        return []
    stripped = strip_suffixes(base)
    if stripped and stripped != base:
        return [base, stripped]
    return [base]


@lru_cache(maxsize=1)
def load_directory() -> tuple[DirectoryEntry, ...]:
    payload = json.loads(DIRECTORY_PATH.read_text(encoding="utf-8"))
    entries: list[DirectoryEntry] = []
    for index, raw in enumerate(payload["entries"]):
        state = str(raw.get("ownership") or "")
        if state not in _OWNERSHIP:
            raise ValueError(f"Unknown ownership for {raw.get('brand')!r}")
        ticker = raw.get("ticker")
        if isinstance(ticker, str) and ticker.strip():
            ticker_text: str | None = ticker.strip().upper()
        else:
            ticker_text = None
        parent = raw.get("parent_name")
        note = raw.get("note")
        aliases = tuple(
            str(alias).strip()
            for alias in (raw.get("aliases") or [])
            if str(alias).strip()
        )
        entries.append(
            DirectoryEntry(
                brand=str(raw.get("brand") or "").strip(),
                aliases=aliases,
                state=state,
                ticker=ticker_text,
                parent_name=str(parent).strip() if isinstance(parent, str) and parent.strip() else None,
                note=str(note).strip() if isinstance(note, str) and note.strip() else None,
                logo_url=_http_logo(raw.get("logo_url")),
                index=index,
            )
        )
    return tuple(entries)


@lru_cache(maxsize=1)
def load_copy() -> dict:
    return json.loads(COPY_PATH.read_text(encoding="utf-8"))


def _boundary_prefix(prefix: str, full: str) -> bool:
    if len(prefix) < 2 or len(prefix) >= len(full):
        return False
    return full.startswith(prefix) and full[len(prefix)] == " "


def _word_or_embedded(needle: str, haystack: str) -> bool:
    """Whole-word phrase, or a token prefix of 5+ characters (pepsi/pepsico)."""
    if len(needle) < 3 or not haystack:
        return False
    needle_words = needle.split()
    hay_words = haystack.split()
    width = len(needle_words)
    if width and width <= len(hay_words):
        for start in range(len(hay_words) - width + 1):
            if hay_words[start : start + width] == needle_words:
                return True
    if width == 1 and len(needle) >= 5:
        for token in hay_words:
            if len(token) > len(needle) and token.startswith(needle):
                return True
    return False


def _match_rank(query: str, target: str, exact: int, prefix: int, word: int) -> int | None:
    if not query or not target:
        return None
    if query == target:
        return exact
    if _boundary_prefix(query, target) or _boundary_prefix(target, query):
        return prefix
    if _word_or_embedded(query, target) or _word_or_embedded(target, query):
        return word
    return None


def _best_field_rank(
    query_forms: list[str],
    text: str | None,
    exact: int,
    prefix: int,
    word: int,
) -> int | None:
    best: int | None = None
    for target in _name_forms(text):
        for query in query_forms:
            rank = _match_rank(query, target, exact, prefix, word)
            if rank is not None and (best is None or rank < best):
                best = rank
    return best


def _score_fields(
    query_forms: list[str],
    fields: list[tuple[str | None, int, int, int, str | None]],
) -> tuple[int, str | None] | None:
    best_rank: int | None = None
    best_alias: str | None = None
    for text, exact, prefix, word, alias in fields:
        rank = _best_field_rank(query_forms, text, exact, prefix, word)
        if rank is None:
            continue
        if best_rank is None or rank < best_rank:
            best_rank = rank
            best_alias = alias
    if best_rank is None:
        return None
    return best_rank, best_alias


def _directory_fields(
    entry: DirectoryEntry,
) -> list[tuple[str | None, int, int, int, str | None]]:
    fields: list[tuple[str | None, int, int, int, str | None]] = [
        (entry.brand, _EXACT_BRAND, _EXACT_BRAND + _PREFIX, _EXACT_BRAND + _WORD, None)
    ]
    for alias in entry.aliases:
        fields.append((alias, _EXACT_ALIAS, _EXACT_ALIAS + _PREFIX, _EXACT_ALIAS + _WORD, alias))
    if entry.ticker:
        fields.append(
            (entry.ticker, _EXACT_TICKER, _EXACT_TICKER + _PREFIX, _EXACT_TICKER + _WORD, None)
        )
    if entry.parent_name:
        fields.append(
            (entry.parent_name, _EXACT_PARENT, _EXACT_PARENT + _PREFIX, _EXACT_PARENT + _WORD, None)
        )
    return fields


def _company_fields(company: Company) -> list[tuple[str | None, int, int, int, str | None]]:
    short = (company.short_name or "").strip()
    name = (company.company_name or "").strip()
    fields: list[tuple[str | None, int, int, int, str | None]] = []
    if short:
        fields.append((short, _EXACT_BRAND, _EXACT_BRAND + _PREFIX, _EXACT_BRAND + _WORD, None))
    if name and normalize_name(name) != normalize_name(short):
        fields.append((name, _EXACT_COMPANY, _EXACT_COMPANY + _PREFIX, _EXACT_COMPANY + _WORD, None))
    # An exact ticker is as strong as an exact brand so "AMD" is the company,
    # not a brand that merely lists the ticker as an alias. Prefix stays weaker.
    fields.append((company.ticker, _EXACT_BRAND, _EXACT_TICKER + _PREFIX, _EXACT_TICKER + _WORD, None))
    return fields


def _dedup_key(item: Resolved) -> tuple[str, str]:
    if item.state in {"catalog_public", "other_public"} and item.ticker:
        return (item.state, item.ticker)
    return (item.state, normalize_name(item.brand_name))


def _search_hits(query: str, companies: list[Company], limit: int) -> list[Resolved]:
    query_forms = _name_forms(query)
    if not query_forms:
        return []
    scored: list[tuple[int, int, int, Resolved]] = []
    for entry in load_directory():
        found = _score_fields(query_forms, _directory_fields(entry))
        if found is None:
            continue
        rank, alias = found
        scored.append(
            (
                rank,
                _STATE_RANK[entry.state],
                entry.index,
                Resolved(
                    state=entry.state,
                    brand_name=entry.brand,
                    matched_alias=alias,
                    parent_name=entry.parent_name,
                    ticker=entry.ticker,
                    directory_note=entry.note,
                    logo_url=entry.logo_url,
                ),
            )
        )
    for offset, company in enumerate(companies):
        found = _score_fields(query_forms, _company_fields(company))
        if found is None:
            continue
        rank, _alias = found
        short = (company.short_name or "").strip()
        scored.append(
            (
                rank,
                _STATE_RANK["catalog_public"],
                100_000 + offset,
                Resolved(
                    state="catalog_public",
                    brand_name=short or company.company_name,
                    matched_alias=None,
                    parent_name=company.company_name,
                    ticker=company.ticker,
                    directory_note=None,
                ),
            )
        )
    scored.sort(key=lambda item: (item[0], item[1], item[2]))
    seen: set[tuple[str, str]] = set()
    chosen: list[Resolved] = []
    for _rank, _state, _index, item in scored:
        key = _dedup_key(item)
        if key in seen:
            continue
        seen.add(key)
        chosen.append(item)
        if len(chosen) >= limit:
            break
    return chosen


def _same_name(brand: str, parent: str | None) -> bool:
    return bool(parent) and brand.strip() == parent.strip()


def ownership_line(item: Resolved) -> str:
    states = load_copy()["states"][item.state]
    if item.state == "private":
        if item.parent_name:
            return states["banner_with_parent_template"].format(
                brand=item.brand_name,
                parent_name=item.parent_name,
            )
        return states["banner_template"].format(brand=item.brand_name)
    if _same_name(item.brand_name, item.parent_name):
        return states["banner_same_name_template"].format(
            brand=item.brand_name,
            parent_name=item.parent_name,
            ticker=item.ticker or "",
        )
    return states["banner_template"].format(
        brand=item.brand_name,
        parent_name=item.parent_name or item.brand_name,
        ticker=item.ticker or "",
    )


def note_for(item: Resolved) -> str | None:
    copy = load_copy()
    if item.state == "private":
        blurbs = copy["private_company_blurbs"]["entries"]
        return (
            blurbs.get(item.brand_name)
            or item.directory_note
            or copy["states"]["private"]["default_explanation"]
        )
    if item.state == "other_public":
        if item.directory_note:
            return item.directory_note
        return copy["states"]["other_public"]["explanation_template"].format(
            parent_name=item.parent_name or "",
            ticker=item.ticker or "",
        )
    return None


def _empty_message(query: str) -> str:
    block = load_copy()["states"]["not_found"]
    return block["search_title_template"].format(query=query) + " " + block["search_body"]


def _user_view(db: Session, user_id: str | None) -> _UserView:
    if user_id is None or not user_id.strip():
        return _UserView(frozenset(), frozenset())
    key = user_id.strip()
    user = db.get(User, key)
    if user is None:
        raise HTTPException(status_code=404, detail=USER_NOT_FOUND)
    interests = frozenset(
        row.interest for row in db.query(UserInterest).filter(UserInterest.user_id == key).all()
    )
    liked = frozenset(
        row.ticker for row in db.query(Like).filter(Like.user_id == key).all()
    )
    return _UserView(interests, liked)


def _pick_link(links: list[CompanyInterest], interests: frozenset[str]) -> CompanyInterest | None:
    chosen = choose_interest_link(links, set(interests))
    if chosen is not None:
        return chosen
    if not links:
        return None
    order = {name: index for index, name in enumerate(ALLOWED_INTERESTS)}
    return min(links, key=lambda link: (order.get(link.interest, 99), link.interest))


def _cards_by_ticker(
    db: Session,
    tickers: list[str],
    view: _UserView,
    companies: dict[str, Company],
) -> dict[str, tuple[dict | None, bool]]:
    if not tickers:
        return {}
    links_by: dict[str, list[CompanyInterest]] = {}
    for link in db.query(CompanyInterest).filter(CompanyInterest.ticker.in_(tickers)).all():
        links_by.setdefault(link.ticker, []).append(link)
    built: dict[str, tuple[dict | None, bool]] = {}
    for ticker in tickers:
        company = companies.get(ticker)
        if company is None:
            company = db.get(Company, ticker)
        if company is None or company.status != "active":
            built[ticker] = (None, False)
            continue
        link = _pick_link(links_by.get(ticker, []), view.interests)
        card = public_card(company, link) if link is not None else None
        built[ticker] = (card, ticker in view.liked)
    return built


def _result_payload(item: Resolved, card: dict | None, already_liked: bool) -> dict:
    catalog = item.state == "catalog_public"
    if catalog:
        logo = _http_logo(card.get("logo_url")) if isinstance(card, dict) else None
    else:
        logo = _http_logo(item.logo_url)
    return {
        "state": item.state,
        "brand_name": item.brand_name,
        "matched_alias": item.matched_alias,
        "parent_name": item.parent_name,
        "ticker": item.ticker,
        "ownership_line": ownership_line(item),
        "note": note_for(item),
        "already_liked": already_liked if catalog else False,
        "card": card if catalog else None,
        "logo_url": logo,
        "current_price": None,
        "price_change_percent": None,
    }


def search_brands(
    db: Session,
    query: str,
    user_id: str | None = None,
    limit: int = 8,
) -> dict:
    text = query.strip()
    if not text:
        raise HTTPException(status_code=400, detail=BAD_REQUEST)
    view = _user_view(db, user_id)
    companies = (
        db.query(Company)
        .filter(Company.status == "active", Company.is_curated.is_(True))
        .order_by(Company.ticker.asc())
        .all()
    )
    hits = _search_hits(text, companies, limit)
    by_ticker = {company.ticker: company for company in companies}
    attempted: set[str] = set()
    fallback_rows: list[dict] = []
    if not hits and len(text) >= 2:
        kind, fallback, attempted = _fallback_lookup(db, view, text, by_ticker)
        if kind == "hit" and fallback is not None:
            fallback_rows.append(fallback)
    catalog_tickers = [
        item.ticker for item in hits if item.state == "catalog_public" and item.ticker
    ]
    cards = _cards_by_ticker(db, catalog_tickers, view, by_ticker)
    results = []
    for item in hits:
        card = None
        already = False
        if item.state == "catalog_public" and item.ticker:
            card, already = cards.get(item.ticker, (None, False))
        results.append(_result_payload(item, card, already))
    results.extend(fallback_rows)
    _hydrate_directory_quotes(db, results, attempted)
    return {
        "query": text,
        "results": results,
        "empty_message": None if results else _empty_message(text),
    }


def _clean(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _split_tokens(value: str | None) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in re.split(r"[,;]", value) if part.strip()]


def _barcode_word_prefix(prefix: str, full: str) -> bool:
    if len(prefix) < 4 or len(prefix) >= len(full):
        return False
    return full.startswith(prefix) and full[len(prefix)] == " "


def _barcode_phrase(needle: str, haystack: str) -> bool:
    if len(needle) < 4 or needle == haystack:
        return False
    needle_words = needle.split()
    hay_words = haystack.split()
    width = len(needle_words)
    if not width or width > len(hay_words):
        return False
    for start in range(len(hay_words) - width + 1):
        if hay_words[start : start + width] == needle_words:
            return True
    return False


def _barcode_loose(left: str, right: str) -> bool:
    return (
        _barcode_word_prefix(left, right)
        or _barcode_word_prefix(right, left)
        or _barcode_phrase(left, right)
        or _barcode_phrase(right, left)
    )


def _barcode_quality(candidate: str, name: str, kind: int) -> int | None:
    if not candidate or not name:
        return None
    if candidate == name:
        return kind
    if _barcode_loose(candidate, name):
        return 3 + kind
    return None


def _match_token(token: str) -> tuple[int, int, int, DirectoryEntry, str | None] | None:
    candidate_forms = _name_forms(token)
    if not candidate_forms:
        return None
    best_key: tuple[int, int, int] | None = None
    best: tuple[DirectoryEntry, str | None] | None = None
    for entry in load_directory():
        fields: list[tuple[str, int, str | None]] = [(entry.brand, 0, None)]
        fields.extend((alias, 1, alias) for alias in entry.aliases)
        if entry.parent_name:
            fields.append((entry.parent_name, 2, None))
        for text, kind, alias in fields:
            for name in _name_forms(text):
                for candidate in candidate_forms:
                    quality = _barcode_quality(candidate, name, kind)
                    if quality is None:
                        continue
                    key = (quality, _STATE_RANK[entry.state], entry.index)
                    if best_key is None or key < best_key:
                        best_key = key
                        best = (entry, alias if kind == 1 else None)
    if best_key is None or best is None:
        return None
    entry, alias = best
    return (best_key[0], best_key[1], best_key[2], entry, alias)


def _best_token_match(
    tokens: list[str],
) -> tuple[DirectoryEntry, str | None] | None:
    found: list[tuple[tuple[int, int, int, int], DirectoryEntry, str | None]] = []
    for token_index, token in enumerate(tokens):
        matched = _match_token(token)
        if matched is None:
            continue
        quality, state_rank, entry_index, entry, alias = matched
        found.append(((quality, state_rank, token_index, entry_index), entry, alias))
    if not found:
        return None
    found.sort(key=lambda item: item[0])
    _key, entry, alias = found[0]
    return entry, alias


def match_product_brands(
    brands: str | None,
    brand_owner: str | None,
) -> tuple[DirectoryEntry, str | None] | None:
    """Match brands first. brand_owner is used only when no brands token hits."""
    brand_match = _best_token_match(_split_tokens(brands))
    if brand_match is not None:
        return brand_match
    return _best_token_match(_split_tokens(brand_owner))


def _scanned_brand(
    brands: str | None,
    brand_owner: str | None,
    matched_brand: str | None,
) -> str | None:
    brand_tokens = _split_tokens(brands)
    if brand_tokens:
        return brand_tokens[0]
    owner_tokens = _split_tokens(brand_owner)
    if owner_tokens:
        return owner_tokens[0]
    return matched_brand


def _unmapped_message(scanned: str | None, product_name: str | None) -> str:
    block = load_copy()["states"]["not_found"]
    if scanned and product_name:
        return block["barcode_with_brand_title_template"].format(
            brand=scanned,
            product_name=product_name,
        )
    if product_name:
        return block["barcode_with_product_title_template"].format(product_name=product_name)
    return block["barcode_unknown_title"]


def _unknown_barcode_message() -> str:
    return load_copy()["states"]["not_found"]["barcode_unknown_title"]


def _unavailable_message() -> str:
    return load_copy()["errors"]["barcode_service_unavailable"]


def _barcode_payload(
    *,
    barcode: str,
    state: str,
    product_name: str | None,
    scanned_brand: str | None,
    source: str | None,
    lookup_available: bool,
    result: dict | None,
    message: str | None,
) -> dict:
    return {
        "barcode": barcode,
        "state": state,
        "product_name": product_name,
        "scanned_brand": scanned_brand,
        "source": source,
        "lookup_available": lookup_available,
        "result": result,
        "message": message,
    }


def _result_for_entry(
    db: Session,
    view: _UserView,
    entry: DirectoryEntry,
    matched_alias: str | None,
) -> dict:
    item = Resolved(
        state=entry.state,
        brand_name=entry.brand,
        matched_alias=matched_alias,
        parent_name=entry.parent_name,
        ticker=entry.ticker,
        directory_note=entry.note,
        logo_url=entry.logo_url,
    )
    card = None
    already = False
    if item.state == "catalog_public" and item.ticker:
        cards = _cards_by_ticker(db, [item.ticker], view, {})
        card, already = cards.get(item.ticker, (None, False))
    payload = _result_payload(item, card, already)
    _hydrate_directory_quotes(db, [payload], set())
    return payload


def _from_cached_product(
    db: Session,
    view: _UserView,
    barcode: str,
    source: str | None,
    product_name: str | None,
    brands: str | None,
    brand_owner: str | None,
) -> dict:
    matched = match_product_brands(brands, brand_owner)
    scanned = _scanned_brand(
        brands,
        brand_owner,
        matched[0].brand if matched is not None else None,
    )
    if matched is None:
        fallback = _barcode_fallback(db, view, brands, brand_owner)
        if fallback is not None:
            return _barcode_payload(
                barcode=barcode,
                state=fallback["state"],
                product_name=product_name,
                scanned_brand=scanned,
                source=source,
                lookup_available=True,
                result=fallback,
                message=None,
            )
        return _barcode_payload(
            barcode=barcode,
            state="not_found",
            product_name=product_name,
            scanned_brand=scanned,
            source=source,
            lookup_available=True,
            result=None,
            message=_unmapped_message(scanned, product_name),
        )
    entry, alias = matched
    result = _result_for_entry(db, view, entry, alias)
    return _barcode_payload(
        barcode=barcode,
        state=result["state"],
        product_name=product_name,
        scanned_brand=scanned,
        source=source,
        lookup_available=True,
        result=result,
        message=None,
    )


def _fresh(row: BarcodeCache, now: datetime) -> bool:
    fetched = row.fetched_at
    if fetched is None:
        return False
    if fetched.tzinfo is not None:
        fetched = fetched.astimezone(timezone.utc).replace(tzinfo=None)
    age = (now - fetched).total_seconds()
    if age < 0:
        return True
    if row.status == "found":
        return age < FOUND_TTL_SECONDS
    if row.status == "miss":
        return age < MISS_TTL_SECONDS
    return False


def _save_cache(
    db: Session,
    barcode: str,
    *,
    status: str,
    source: str | None,
    product_name: str | None,
    brands: str | None,
    brand_owner: str | None,
) -> None:
    row = db.get(BarcodeCache, barcode)
    now = utcnow()
    if row is None:
        db.add(
            BarcodeCache(
                barcode=barcode,
                status=status,
                source=source,
                product_name=product_name,
                brands=brands,
                brand_owner=brand_owner,
                fetched_at=now,
            )
        )
    else:
        row.status = status
        row.source = source
        row.product_name = product_name
        row.brands = brands
        row.brand_owner = brand_owner
        row.fetched_at = now
    db.commit()


def _outbound_allowed() -> bool:
    flag = os.environ.get("FUND_OFFLINE", "").strip().lower()
    if flag in {"1", "true", "yes", "on"}:
        return False
    if "pytest" in sys.modules:
        return False
    return True


def _pace() -> None:
    global _last_outbound_at
    with _pace_lock:
        now = time.monotonic()
        wait = MIN_INTERVAL_SECONDS - (now - _last_outbound_at)
        if _last_outbound_at and wait > 0:
            time.sleep(wait)
            now = time.monotonic()
        _last_outbound_at = now


def http_get_json(url: str, timeout: float = TIMEOUT_SECONDS) -> tuple[int, dict | None]:
    """GET one provider URL. HTTP errors come back as status codes."""
    _pace()
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read(MAX_RESPONSE_BYTES + 1)
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpstreamError(str(exc)) from exc
    if len(payload) > MAX_RESPONSE_BYTES:
        raise UpstreamError("response too large")
    try:
        body = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpstreamError("bad json") from exc
    if not isinstance(body, dict):
        raise UpstreamError("bad json")
    return int(status), body


_DEFAULT_HTTP_GET = http_get_json


def _is_hit(body: dict) -> bool:
    return body.get("status") in (1, 1.0, "1")


def _is_confirmed_miss(status: int, body: dict | None) -> bool:
    if status == 404:
        return True
    return status == 200 and isinstance(body, dict) and body.get("status") in (0, 0.0, "0")


def _product_fields(body: dict) -> tuple[str | None, str | None, str | None]:
    product = body.get("product")
    if not isinstance(product, dict):
        product = {}

    def pick(key: str) -> str | None:
        if key in product and _clean(product.get(key)):
            return _clean(product.get(key))
        return _clean(body.get(key))

    return pick("product_name"), pick("brands"), pick("brand_owner")


def fetch_product(code: str) -> FetchResult:
    """Cascade the three providers. Stop on the first status=1 hit.

    The real HTTP helper is refused under pytest and when FUND_OFFLINE=1.
    A test that replaces `http_get_json` still runs the cascade.
    """
    if http_get_json is _DEFAULT_HTTP_GET and not _outbound_allowed():
        return FetchResult(kind="unavailable")
    errors = 0
    for source, template in _PROVIDERS:
        url = template.format(code=code)
        try:
            status, body = http_get_json(url, TIMEOUT_SECONDS)
        except (UpstreamError, TimeoutError, urllib.error.URLError, OSError):
            errors += 1
            continue
        if status == 200 and isinstance(body, dict) and _is_hit(body):
            product_name, brands, brand_owner = _product_fields(body)
            return FetchResult(
                kind="found",
                source=source,
                product_name=product_name,
                brands=brands,
                brand_owner=brand_owner,
            )
        if _is_confirmed_miss(status, body):
            continue
        errors += 1
    if errors:
        return FetchResult(kind="error")
    return FetchResult(kind="miss")


def lookup_barcode(db: Session, code: str, user_id: str | None = None) -> dict:
    barcode = normalize_barcode(code)
    if barcode is None:
        raise HTTPException(status_code=400, detail=BAD_REQUEST)
    view = _user_view(db, user_id)
    row = db.get(BarcodeCache, barcode)
    if row is not None and _fresh(row, utcnow()):
        if row.status == "miss":
            return _barcode_payload(
                barcode=barcode,
                state="not_found",
                product_name=None,
                scanned_brand=None,
                source=None,
                lookup_available=True,
                result=None,
                message=_unknown_barcode_message(),
            )
        if row.status == "found":
            return _from_cached_product(
                db,
                view,
                barcode,
                row.source,
                row.product_name,
                row.brands,
                row.brand_owner,
            )
    fetched = fetch_product(barcode)
    if fetched.kind in {"unavailable", "error"}:
        return _barcode_payload(
            barcode=barcode,
            state="not_found",
            product_name=None,
            scanned_brand=None,
            source=None,
            lookup_available=False,
            result=None,
            message=_unavailable_message(),
        )
    if fetched.kind == "miss":
        _save_cache(
            db,
            barcode,
            status="miss",
            source=None,
            product_name=None,
            brands=None,
            brand_owner=None,
        )
        return _barcode_payload(
            barcode=barcode,
            state="not_found",
            product_name=None,
            scanned_brand=None,
            source=None,
            lookup_available=True,
            result=None,
            message=_unknown_barcode_message(),
        )
    _save_cache(
        db,
        barcode,
        status="found",
        source=fetched.source,
        product_name=fetched.product_name,
        brands=fetched.brands,
        brand_owner=fetched.brand_owner,
    )
    return _from_cached_product(
        db,
        view,
        barcode,
        fetched.source,
        fetched.product_name,
        fetched.brands,
        fetched.brand_owner,
    )


def _http_logo(value: object) -> str | None:
    """Keep http(s) logo URLs. Anything else becomes None."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    lowered = text.lower()
    if lowered.startswith("https://") or lowered.startswith("http://"):
        return text
    return None


def _public_company_note(exchange: str | None, industry: str | None) -> str:
    market = (exchange or "").strip()
    sector = (industry or "").strip()
    if market and sector:
        return f"Public company traded on {market} ({sector})."
    if market:
        return f"Public company traded on {market}."
    if sector:
        return f"Public company ({sector})."
    return "Public company."


def _description_has_query(query: str, description: object) -> bool:
    if not isinstance(description, str):
        return False
    words = normalize_name(query).split()
    if not words:
        return False
    hay = set(normalize_name(description).split())
    return all(word in hay for word in words)


def pick_us_equity(query: str, results: list) -> dict | None:
    """Top US equity from a Finnhub `/search` result list.

    An exact ticker may be any security type. Every other row must be a
    Common Stock, ADR, or REIT, use a clean US symbol, and (for a query of
    at least 3 characters) contain the normalized query words in its
    description. At most one match is returned.
    """
    text = (query or "").strip()
    if len(text) < 2 or not isinstance(results, list):
        return None
    exact: list[dict] = []
    described: list[dict] = []
    allow_description = len(text) >= 3
    folded = text.casefold()
    for item in results:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol") or "").strip().upper()
        if not symbol or _US_SYMBOL.fullmatch(symbol) is None:
            continue
        is_exact = symbol.casefold() == folded
        kind = str(item.get("type") or "").strip()
        if not is_exact and kind not in _US_EQUITY_TYPES:
            continue
        if is_exact:
            exact.append(item)
            continue
        if allow_description and _description_has_query(text, item.get("description")):
            described.append(item)
    if exact:
        return exact[0]
    if described:
        return described[0]
    return None


def finnhub_get_json(url: str, timeout: float = FINNHUB_TIMEOUT_SECONDS) -> tuple[int, dict | list | None]:
    """GET one Finnhub URL through the shared 1.1s throttle.

    The API token stays in a header. HTTP statuses, including 429, come
    back as codes. Timeouts and transport failures raise UpstreamError and
    must not be cached.
    """
    finnhub_mod.pace_finnhub()
    token = os.environ.get("FINNHUB_API_KEY", "").strip()
    request = urllib.request.Request(
        url,
        headers={
            "X-Finnhub-Token": token,
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read(MAX_RESPONSE_BYTES + 1)
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpstreamError(str(exc)) from exc
    if len(payload) > MAX_RESPONSE_BYTES:
        raise UpstreamError("response too large")
    try:
        body = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpstreamError("bad json") from exc
    if isinstance(body, (dict, list)):
        return int(status), body
    raise UpstreamError("bad json")


_DEFAULT_FINNHUB_GET = finnhub_get_json


def _finnhub_enabled() -> bool:
    """True for an injected helper, or for a keyed live process outside pytest."""
    if finnhub_get_json is not _DEFAULT_FINNHUB_GET:
        return True
    if not os.environ.get("FINNHUB_API_KEY", "").strip():
        return False
    flag = os.environ.get("FUND_OFFLINE", "").strip().lower()
    if flag in {"1", "true", "yes", "on"}:
        return False
    if "pytest" in sys.modules:
        return False
    return True


def _finnhub_url(path: str, params: dict[str, str]) -> str:
    return FINNHUB_BASE + "/" + path + "?" + urllib.parse.urlencode(params)


def _cache_age(when: datetime | None, now: datetime) -> float | None:
    if when is None:
        return None
    if when.tzinfo is not None:
        when = when.astimezone(timezone.utc).replace(tzinfo=None)
    return (now - when).total_seconds()


def _within_ttl(when: datetime | None, now: datetime, ttl: float) -> bool:
    age = _cache_age(when, now)
    if age is None:
        return False
    if age < 0:
        return True
    return age < ttl


def _quote_pair(row: DiscoverFinnhubCache) -> tuple[float | None, float | None]:
    price, pct = finnhub_mod._price_from_quote(
        {"c": row.current_price, "dp": row.price_change_percent}
    )
    return price, pct


def _finnhub_call(path: str, params: dict[str, str]) -> tuple[str, dict | None]:
    """Return ('ok', body) or ('error', None). Errors are not cached."""
    try:
        status, body = finnhub_get_json(_finnhub_url(path, params), FINNHUB_TIMEOUT_SECONDS)
    except (UpstreamError, TimeoutError, urllib.error.URLError, OSError):
        return "error", None
    if status != 200 or not isinstance(body, dict):
        return "error", None
    return "ok", body


def _upsert_cache(db: Session, key: str, **fields) -> DiscoverFinnhubCache:
    row = db.get(DiscoverFinnhubCache, key)
    if row is None:
        row = DiscoverFinnhubCache(query_key=key, found=False, fetched_at=utcnow())
        db.add(row)
    for name, value in fields.items():
        setattr(row, name, value)
    db.commit()
    db.refresh(row)
    return row


def _remember_miss(db: Session, key: str) -> None:
    now = utcnow()
    _upsert_cache(
        db,
        key,
        found=False,
        ticker=None,
        company_name=None,
        exchange=None,
        industry=None,
        logo_url=None,
        current_price=None,
        price_change_percent=None,
        quote_fetched_at=None,
        fetched_at=now,
    )


def _remember_hit(
    db: Session,
    key: str,
    *,
    ticker: str,
    name: str,
    exchange: str | None,
    industry: str | None,
    logo: str | None,
    price: float | None,
    pct: float | None,
    quote_at: datetime | None,
) -> DiscoverFinnhubCache:
    return _upsert_cache(
        db,
        key,
        found=True,
        ticker=ticker,
        company_name=name,
        exchange=exchange,
        industry=industry,
        logo_url=logo,
        current_price=price,
        price_change_percent=pct,
        quote_fetched_at=quote_at,
        fetched_at=utcnow(),
    )


def _search_is_conclusive(body: dict) -> bool:
    return "count" in body or "result" in body


def _resolve_live(
    db: Session,
    key: str,
    query: str,
) -> tuple[str, DiscoverFinnhubCache | None, set[str]]:
    """Look up one query. ('hit', row, tickers), ('miss', None, empty), or error."""
    kind, body = _finnhub_call("search", {"q": query.strip(), "exchange": "US"})
    if kind != "ok" or body is None or not _search_is_conclusive(body):
        return "error", None, set()
    results = body.get("result") if isinstance(body.get("result"), list) else []
    picked = pick_us_equity(query, results)
    if picked is None:
        _remember_miss(db, key)
        return "miss", None, set()
    symbol = str(picked.get("symbol") or "").strip().upper()
    kind, profile = _finnhub_call("stock/profile2", {"symbol": symbol})
    if kind != "ok" or profile is None:
        return "error", None, set()
    if len(profile) == 0:
        _remember_miss(db, key)
        return "miss", None, set()
    name = _clean(profile.get("name")) or query.strip()
    exchange = _clean(profile.get("exchange"))
    industry = _clean(profile.get("finnhubIndustry"))
    logo = _http_logo(profile.get("logo"))
    price = None
    pct = None
    quote_at = None
    qkind, quote = _finnhub_call("quote", {"symbol": symbol})
    if qkind == "ok" and isinstance(quote, dict):
        price, pct = finnhub_mod._price_from_quote(quote)
        quote_at = utcnow()
    row = _remember_hit(
        db,
        key,
        ticker=symbol,
        name=name,
        exchange=exchange,
        industry=industry,
        logo=logo,
        price=price,
        pct=pct,
        quote_at=quote_at,
    )
    return "hit", row, {symbol}


def _refresh_quote(db: Session, row: DiscoverFinnhubCache) -> None:
    if not row.ticker:
        return
    kind, quote = _finnhub_call("quote", {"symbol": row.ticker})
    if kind != "ok" or not isinstance(quote, dict):
        return
    price, pct = finnhub_mod._price_from_quote(quote)
    row.current_price = price
    row.price_change_percent = pct
    row.quote_fetched_at = utcnow()
    db.commit()
    db.refresh(row)


def _freshest_quote_row(
    db: Session,
    ticker: str,
    now: datetime,
) -> DiscoverFinnhubCache | None:
    symbol = ticker.strip().upper()
    if not symbol:
        return None
    rows = (
        db.query(DiscoverFinnhubCache)
        .filter(DiscoverFinnhubCache.ticker == symbol)
        .all()
    )
    fresh = [
        row
        for row in rows
        if _within_ttl(row.quote_fetched_at, now, FINNHUB_QUOTE_TTL_SECONDS)
    ]
    if not fresh:
        return None
    fresh.sort(key=lambda row: row.quote_fetched_at or datetime.min, reverse=True)
    return fresh[0]


def _result_from_resolution(
    db: Session,
    view: _UserView,
    row: DiscoverFinnhubCache,
    companies: dict[str, Company],
) -> dict | None:
    ticker = (row.ticker or "").strip().upper()
    if not ticker:
        return None
    company = companies.get(ticker)
    if company is not None and company.status == "active":
        short = (company.short_name or "").strip()
        item = Resolved(
            state="catalog_public",
            brand_name=short or company.company_name,
            matched_alias=None,
            parent_name=company.company_name,
            ticker=company.ticker,
            directory_note=None,
        )
        cards = _cards_by_ticker(db, [company.ticker], view, companies)
        card, already = cards.get(company.ticker, (None, False))
        return _result_payload(item, card, already)
    name = (row.company_name or "").strip() or ticker
    item = Resolved(
        state="other_public",
        brand_name=name,
        matched_alias=None,
        parent_name=name,
        ticker=ticker,
        directory_note=_public_company_note(row.exchange, row.industry),
        logo_url=row.logo_url,
    )
    payload = _result_payload(item, None, False)
    if _within_ttl(row.quote_fetched_at, utcnow(), FINNHUB_QUOTE_TTL_SECONDS):
        price, pct = _quote_pair(row)
        payload["current_price"] = price
        payload["price_change_percent"] = pct
    return payload


def _fallback_lookup(
    db: Session,
    view: _UserView,
    query: str,
    companies: dict[str, Company],
) -> tuple[str, dict | None, set[str]]:
    """Resolve one query. kind is hit, miss, error, or skipped."""
    if not _finnhub_enabled():
        return "skipped", None, set()
    text = query.strip()
    if len(text) < 2:
        return "skipped", None, set()
    key = normalize_name(text)
    if not key:
        return "skipped", None, set()
    now = utcnow()
    row = db.get(DiscoverFinnhubCache, key)
    if row is not None and not row.found and _within_ttl(row.fetched_at, now, FINNHUB_MISS_TTL_SECONDS):
        return "miss", None, set()
    if row is not None and row.found and _within_ttl(row.fetched_at, now, FINNHUB_PROFILE_TTL_SECONDS):
        attempted: set[str] = set()
        symbol = (row.ticker or "").strip().upper()
        if symbol and not _within_ttl(row.quote_fetched_at, now, FINNHUB_QUOTE_TTL_SECONDS):
            attempted.add(symbol)
            _refresh_quote(db, row)
        result = _result_from_resolution(db, view, row, companies)
        if result is None:
            return "error", None, attempted
        return "hit", result, attempted
    kind, resolved, attempted = _resolve_live(db, key, text)
    if kind != "hit" or resolved is None:
        return kind, None, attempted
    result = _result_from_resolution(db, view, resolved, companies)
    if result is None:
        return "error", None, attempted
    return "hit", result, attempted


def _active_companies(db: Session) -> dict[str, Company]:
    rows = (
        db.query(Company)
        .filter(Company.status == "active", Company.is_curated.is_(True))
        .all()
    )
    return {company.ticker: company for company in rows}


def _barcode_fallback(
    db: Session,
    view: _UserView,
    brands: str | None,
    brand_owner: str | None,
) -> dict | None:
    """Try Finnhub for a scanned brand, then its owner, after a directory miss."""
    if not _finnhub_enabled():
        return None
    seen: set[str] = set()
    candidates: list[str] = []
    for token in _split_tokens(brands) + _split_tokens(brand_owner):
        text = token.strip()
        key = normalize_name(text)
        if len(text) < 2 or not key or key in seen:
            continue
        seen.add(key)
        candidates.append(text)
    if not candidates:
        return None
    companies = _active_companies(db)
    for text in candidates:
        kind, result, _attempted = _fallback_lookup(db, view, text, companies)
        if kind == "hit" and result is not None:
            return result
        if kind == "error":
            return None
    return None


def _fetch_directory_quote(db: Session, symbol: str) -> tuple[float | None, float | None]:
    kind, quote = _finnhub_call("quote", {"symbol": symbol})
    if kind != "ok" or not isinstance(quote, dict):
        return None, None
    price, pct = finnhub_mod._price_from_quote(quote)
    now = utcnow()
    key = "ticker:" + symbol
    row = db.get(DiscoverFinnhubCache, key)
    if row is None:
        row = DiscoverFinnhubCache(
            query_key=key,
            found=True,
            ticker=symbol,
            fetched_at=now,
        )
        db.add(row)
    row.ticker = symbol
    row.found = True
    row.current_price = price
    row.price_change_percent = pct
    row.quote_fetched_at = now
    if row.fetched_at is None:
        row.fetched_at = now
    db.commit()
    return price, pct


def _hydrate_directory_quotes(db: Session, results: list[dict], skip_live: set[str]) -> None:
    """Fill other_public prices from a fresh quote cache, or one live quote."""
    resolved: dict[str, tuple[float | None, float | None]] = {}
    now = utcnow()
    for result in results:
        if result.get("state") != "other_public":
            continue
        ticker = result.get("ticker")
        if not isinstance(ticker, str) or not ticker.strip():
            continue
        symbol = ticker.strip().upper()
        if symbol not in resolved:
            cached = _freshest_quote_row(db, symbol, now)
            if cached is not None:
                resolved[symbol] = _quote_pair(cached)
            elif symbol in skip_live or not _finnhub_enabled():
                resolved[symbol] = (None, None)
            else:
                resolved[symbol] = _fetch_directory_quote(db, symbol)
                now = utcnow()
        price, pct = resolved[symbol]
        result["current_price"] = price
        result["price_change_percent"] = pct


def other_public_for_ticker(ticker: str) -> DirectoryEntry | None:
    """First directory row for this other_public ticker, or None."""
    symbol = (ticker or "").strip().upper()
    if not symbol:
        return None
    for entry in load_directory():
        if entry.state == "other_public" and entry.ticker == symbol:
            return entry
    return None


def private_name_hit(*values: str | None) -> bool:
    """True when any value is a private brand, alias, parent, or ticker."""
    forms: set[str] = set()
    for value in values:
        if not isinstance(value, str) or not value.strip():
            continue
        forms.add(value.strip().upper())
        forms.update(_name_forms(value))
    if not forms:
        return False
    private: set[str] = set()
    for entry in load_directory():
        if entry.state != "private":
            continue
        texts = [entry.brand, entry.parent_name, *entry.aliases]
        if entry.ticker:
            texts.append(entry.ticker)
        for text in texts:
            if not text:
                continue
            private.add(text.strip().upper())
            private.update(_name_forms(text))
    return bool(forms & private)
