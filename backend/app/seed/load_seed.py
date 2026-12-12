"""Load seed_companies.json into the database.

Interests and why lines come only from each company's `interests` list.
`interest_tags` is ignored. `sub_theme` and the three card-insight sentences
are stored on the company row. This loader never writes prices, news, logos,
or sparkline series, and it never writes the file back. Running it twice
updates curated text, including `sub_theme` and the insight sentences, and
leaves cached live fields alone.

When the companies table has `is_curated` (added for Discover likes of stocks
outside the catalog), every seeded ticker is marked curated. A row that was
saved from Discover before its ticker joined the catalog is promoted in place,
so likes and matches on that ticker stay.
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import inspect, text

from app import db as dbmod
from app.interests import ALLOWED_INTERESTS
from app.models import Company, CompanyInterest

SEED_PATH = Path(__file__).resolve().parent / "seed_companies.json"
ALLOWED = set(ALLOWED_INTERESTS)


def load_seed(path: Path | None = None) -> int:
    path = Path(path) if path is not None else SEED_PATH
    payload = json.loads(path.read_text(encoding="utf-8"))
    companies = payload.get("companies") or []
    if dbmod.SessionLocal is None:
        raise RuntimeError("Database is not configured")

    # Look up the session factory at call time so tests can swap databases.
    session = dbmod.SessionLocal()
    try:
        curated_unmapped = _unmapped_is_curated(session)
        for raw in companies:
            _upsert_company(session, raw, curated_unmapped=curated_unmapped)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return len(companies)


def _unmapped_is_curated(session) -> bool:
    """True when the database has is_curated but the model does not map it.

    The model attribute is added with Discover likes. Until then, a database
    that already has the column still needs seeded tickers promoted to curated.
    """
    if hasattr(Company, "is_curated"):
        return False
    bind = session.get_bind()
    inspector = inspect(bind)
    if not inspector.has_table(Company.__tablename__):
        return False
    return any(column["name"] == "is_curated" for column in inspector.get_columns(Company.__tablename__))


def _mark_curated(company: Company) -> None:
    if hasattr(Company, "is_curated"):
        company.is_curated = True


def _upsert_company(session, raw: dict, *, curated_unmapped: bool) -> None:
    ticker = str(raw.get("ticker") or "").strip().upper()
    if not ticker:
        return

    status = str(raw.get("status") or "active").strip().lower()
    company = session.get(Company, ticker)
    if company is None:
        company = Company(
            ticker=ticker,
            company_name=str(raw.get("company_name") or ticker),
            short_name=_text(raw.get("short_name")),
            sub_theme=_text(raw.get("sub_theme")),
            short_description=_text(raw.get("short_description")),
            current_price=None,
            price_change_percent=None,
            holder_count=None,
            latest_news_headline=None,
            latest_news_summary=None,
            latest_news_date=None,
            quarterly_summary=_text(raw.get("quarterly_summary")),
            last_quarter_date=_text(raw.get("last_quarter_date")),
            how_they_make_money=_text(raw.get("how_they_make_money")),
            bull_case=_text(raw.get("bull_case")),
            bear_case=_text(raw.get("bear_case")),
            logo_url=None,
            status=status,
            data_updated_at=None,
        )
        _mark_curated(company)
        session.add(company)
        session.flush()
    else:
        # Curated copy only. Do not wipe a cached price, logo, or headline
        # just because the seed file keeps those fields null on purpose.
        company.company_name = str(raw.get("company_name") or company.company_name)
        company.short_name = _text(raw.get("short_name"))
        company.sub_theme = _text(raw.get("sub_theme"))
        company.short_description = _text(raw.get("short_description"))
        company.quarterly_summary = _text(raw.get("quarterly_summary"))
        company.last_quarter_date = _text(raw.get("last_quarter_date"))
        company.how_they_make_money = _text(raw.get("how_they_make_money"))
        company.bull_case = _text(raw.get("bull_case"))
        company.bear_case = _text(raw.get("bear_case"))
        company.status = status
        _mark_curated(company)

    if curated_unmapped:
        session.execute(
            text("UPDATE companies SET is_curated = :flag WHERE ticker = :ticker"),
            {"flag": True, "ticker": ticker},
        )

    session.query(CompanyInterest).filter(CompanyInterest.ticker == ticker).delete(
        synchronize_session=False
    )

    seen: set[str] = set()
    # ONLY the interests list. interest_tags is not read.
    for item in raw.get("interests") or []:
        if not isinstance(item, dict):
            continue
        interest = str(item.get("interest") or "").strip().lower()
        why_line = str(item.get("why_line") or "").strip()
        if interest not in ALLOWED or interest in seen or not why_line:
            continue
        session.add(CompanyInterest(ticker=ticker, interest=interest, why_line=why_line))
        seen.add(interest)


def _text(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


if __name__ == "__main__":
    from app.db import configure_engine, init_db

    configure_engine()
    init_db()
    count = load_seed()
    print(f"Loaded {count} companies from {SEED_PATH}")
