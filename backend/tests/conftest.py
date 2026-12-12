"""Each test gets its own SQLite file and no Finnhub key."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_file = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + db_file.resolve().as_posix())
    monkeypatch.setenv("FINNHUB_API_KEY", "")
    monkeypatch.setenv("FUN_D_FINNHUB_LIVE", "0")
    # Yahoo sparkline fetches stay off unless a test turns them back on.
    monkeypatch.setenv("FUN_D_SPARKLINE_LIVE", "0")
    monkeypatch.setenv("SEC_USER_AGENT", "")
    # Barcode providers stay offline unless a test replaces the fetcher.
    monkeypatch.setenv("FUND_OFFLINE", "1")
    # The scheduled refresh stays off unless a test opts in and patches the pytest guard.
    monkeypatch.delenv("FUND_BACKGROUND_REFRESH", raising=False)
    # Hidden collaborative signals stay off unless a test sets this to exactly "1".
    monkeypatch.delenv("FUND_COLLAB_SIGNALS", raising=False)

    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client
