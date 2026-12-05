from pathlib import Path

import pytest

from app import discovery

ROOT = Path(__file__).resolve().parents[2]


def apply_migrations(c) -> None:
    for f in sorted((ROOT / "db/migrations").glob("*.sql")):
        c.execute(f.read_text())


@pytest.fixture(autouse=True)
def no_network_discovery(monkeypatch):
    """Tests never call the real Overpass API; tests that need cafes from it patch this."""
    monkeypatch.setattr(discovery, "fetch_cafes", lambda bbox: [])
    from app import places
    monkeypatch.setattr(places, "fetch_places", lambda q, near: [])


@pytest.fixture(autouse=True)
def no_rate_limits(monkeypatch):
    """Most tests make many requests; test_ratelimit.py turns limits back on."""
    from app import ratelimit
    monkeypatch.setattr(ratelimit, "ENABLED", False)
