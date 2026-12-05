"""API tests against a real Postgres + PostGIS database.

Skipped unless DATABASE_URL is set. They wipe and reseed the tables, so
point DATABASE_URL at a throwaway database.
"""
import os
from pathlib import Path

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL not set", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from app.db import conn  # noqa: E402
from app.main import app  # noqa: E402
from conftest import apply_migrations  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
client = TestClient(app)

# Two cafes ~700m apart.
NEAR = (40.7000, -74.0000)
FAR = (40.7063, -74.0000)


@pytest.fixture(autouse=True)
def fresh_db():
    with conn() as c:
        apply_migrations(c)
        c.execute("TRUNCATE photos, checkins, cafes, users, discovered_cells, rate_limits, place_search_cache, request_timings RESTART IDENTITY CASCADE")
        c.execute("INSERT INTO cafes (name, location) VALUES "
                  "('Quiet Corner', ST_MakePoint(%s, %s)::geography), "
                  "('Loud Lounge', ST_MakePoint(%s, %s)::geography)",
                  (NEAR[1], NEAR[0], FAR[1], FAR[0]))
    yield


def checkin(cafe_id, lat, lng, **kw):
    return client.post(f"/cafes/{cafe_id}/checkins", json={"lat": lat, "lng": lng, **kw})


def test_health():
    assert client.get("/health").json() == {"ok": True}


def test_checkin_must_be_within_50m():
    r = checkin(1, *FAR, noise_db=40)
    assert r.status_code == 422
    assert "50m" in r.json()["detail"]
    ok = checkin(1, NEAR[0] + 0.0002, NEAR[1], noise_db=40)  # ~22m away
    assert ok.status_code == 201
    assert ok.json()["noise_band"] == "quiet"


def test_search_ranks_by_mode():
    for _ in range(3):
        assert checkin(1, *NEAR, wifi_down_mbps=150, noise_db=42, outlets="plenty").status_code == 201
        assert checkin(2, *FAR, wifi_down_mbps=4, noise_db=80, outlets="none").status_code == 201
    r = client.get("/cafes", params={"lat": NEAR[0], "lng": NEAR[1], "mode": "focus"}).json()
    assert [c["name"] for c in r["results"]] == ["Quiet Corner", "Loud Lounge"]
    assert r["results"][0]["attributes"]["quiet"]["label"] == "quiet"


def test_radius_filters_far_cafes():
    r = client.get("/cafes", params={"lat": NEAR[0], "lng": NEAR[1], "radius_m": 300}).json()
    assert [c["name"] for c in r["results"]] == ["Quiet Corner"]


def test_cafe_detail_and_404():
    assert client.get("/cafes/1").json()["name"] == "Quiet Corner"
    assert client.get("/cafes/999").status_code == 404
