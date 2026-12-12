"""fun(d) API. Run from the backend folder:

    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

To accept connections from an iPhone on the same Wi-Fi:

    python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app import db as dbmod
from app.db import configure_engine, init_db
from app.errors import DATA_UNAVAILABLE, UnhandledErrorMiddleware, register_exception_handlers
from app.models import Company
from app.routers import alerts, cards, collections, discover, matches, notifications, onboarding, swipes, updates
from app.schemas import API_SERVER_RESPONSES, ApiErrorOut, HealthOut
from app.services.live import start_refresher, stop_refresher
from app.services.scheduler import background_refresh_enabled, start_scheduler, stop_scheduler

logger = logging.getLogger("fund.api")

# backend/app/main.py -> repository root
REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Load again in case the process environment changed after import.
    load_dotenv(REPO_ROOT / ".env", override=False)
    configure_engine()
    init_db()
    from app.seed.load_seed import load_seed

    count = load_seed()
    print(f"fun(d) ready. Loaded {count} companies.", flush=True)
    start_refresher()
    if start_scheduler():
        print("Background refresh: on.", flush=True)
    yield
    stop_scheduler()
    stop_refresher()
    if dbmod.ENGINE is not None:
        dbmod.ENGINE.dispose()


def allowed_origins() -> list[str]:
    """Origins from CORS_ORIGINS (comma-separated). Any origin when unset."""
    raw = os.environ.get("CORS_ORIGINS", "")
    origins = [part.strip() for part in raw.split(",") if part.strip()]
    return origins or ["*"]


def create_app() -> FastAPI:
    app = FastAPI(title="fun(d)", lifespan=lifespan)
    register_exception_handlers(app)
    # add_middleware inserts at the front, so CORSMiddleware must be added
    # last. It then wraps UnhandledErrorMiddleware and can stamp CORS headers
    # onto the 500 JSON.
    app.add_middleware(UnhandledErrorMiddleware)
    # No cookies or auth, so credentials stay off and "*" is a valid default.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins(),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(onboarding.router)
    app.include_router(cards.router)
    app.include_router(swipes.router)
    app.include_router(matches.router)
    app.include_router(updates.router)
    app.include_router(alerts.router)
    app.include_router(collections.router)
    app.include_router(discover.router)
    app.include_router(notifications.router)

    @app.get("/health", response_model=HealthOut, responses={503: {"model": ApiErrorOut}, **API_SERVER_RESPONSES})
    def health() -> HealthOut:
        return _health()

    return app


def _companies_seeded(session) -> int:
    """Curated companies when that column exists, otherwise active companies.

    Discover can save a stock that is not in the curated catalog. Counting
    `is_curated` keeps this number on the seeded catalog once the column
    exists. Without the column, active companies are the seeded catalog.
    """
    query = session.query(Company)
    if hasattr(Company, "is_curated"):
        return query.filter(Company.is_curated.is_(True)).count()
    return query.filter(Company.status == "active").count()


def _health() -> HealthOut:
    """Lightweight connectivity check. The body never includes a URL or a key."""
    if dbmod.ENGINE is None or dbmod.SessionLocal is None:
        raise HTTPException(status_code=503, detail=DATA_UNAVAILABLE)
    try:
        with dbmod.ENGINE.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
        session = dbmod.SessionLocal()
        try:
            seeded = _companies_seeded(session)
        finally:
            session.close()
    except HTTPException:
        raise
    except Exception:
        logger.error("Database health check failed")
        raise HTTPException(status_code=503, detail=DATA_UNAVAILABLE) from None
    backend = "postgresql" if dbmod.ENGINE.dialect.name == "postgresql" else "sqlite"
    configured = bool(os.environ.get("FINNHUB_API_KEY", "").strip())
    return HealthOut(
        status="ok",
        database="ok",
        db_backend=backend,
        companies_seeded=seeded,
        finnhub_configured=configured,
        finnhub="on" if configured else "off",
        background_refresh_enabled=background_refresh_enabled(),
    )


app = create_app()
