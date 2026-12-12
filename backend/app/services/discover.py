"""Brand search and cached UPC/EAN lookup.

Search reads the checked-in directory and the company table. It never calls
the network. Barcode lookup calls three public product databases only after a
cache miss, and only when live calls are allowed. Tests and FUND_OFFLINE=1
skip those calls unless the HTTP helper is replaced.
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
    Like,
    User,
    UserInterest,
)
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
    index: int


@dataclass(frozen=True)
class Resolved:
    state: str
    brand_name: str
    matched_alias: str | None
    parent_name: str | None
    ticker: str | None
    directory_note: str | None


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
        db.query(Company).filter(Company.status == "active").order_by(Company.ticker.asc()).all()
    )
    hits = _search_hits(text, companies, limit)
    by_ticker = {company.ticker: company for company in companies}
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
    )
    card = None
    already = False
    if item.state == "catalog_public" and item.ticker:
        cards = _cards_by_ticker(db, [item.ticker], view, {})
        card, already = cards.get(item.ticker, (None, False))
    return _result_payload(item, card, already)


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
