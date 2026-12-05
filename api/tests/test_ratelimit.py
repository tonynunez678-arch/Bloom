import os

import pytest
from starlette.requests import Request

from app import discovery, ratelimit
from app.ratelimit import Limit, client_ip


def req(peer: str, xff: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", xff.encode())] if xff else []
    return Request({"type": "http", "client": (peer, 1234), "headers": headers})


# --- Who is the visitor? -----------------------------------------------------

def test_without_trusted_hops_the_header_is_ignored():
    assert client_ip(req("127.0.0.1", "6.6.6.6"), hops=0) == "127.0.0.1"


def test_one_hop_behind_a_platform_proxy():
    # The platform appended the real address; the visitor faked the first entry.
    assert client_ip(req("10.0.0.5", "6.6.6.6, 203.0.113.7"), hops=1) == "203.0.113.7"


def test_header_ignored_from_untrusted_peer():
    # Someone calling the API directly from the internet can't pick their address.
    assert client_ip(req("198.51.100.9", "6.6.6.6"), hops=1) == "198.51.100.9"


def test_garbage_or_short_header_falls_back_to_peer():
    assert client_ip(req("10.0.0.5", "not-an-ip"), hops=1) == "10.0.0.5"
    assert client_ip(req("10.0.0.5", "203.0.113.7"), hops=2) == "10.0.0.5"
    assert client_ip(req("10.0.0.5"), hops=1) == "10.0.0.5"


# --- Counting (needs the database) ------------------------------------------

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture
def db(monkeypatch):
    from app.db import conn
    from conftest import apply_migrations
    monkeypatch.setattr(ratelimit, "ENABLED", True)
    with conn() as c:
        apply_migrations(c)
        c.execute("TRUNCATE photos, checkins, cafes, users, discovered_cells, rate_limits, place_search_cache, request_timings RESTART IDENTITY CASCADE")
    return conn


@needs_db
def test_fixed_window(db):
    lim = Limit("t", 2, 60)
    assert ratelimit.hit("a", lim, now=120)[0]
    assert ratelimit.hit("a", lim, now=150)[0]
    allowed, retry = ratelimit.hit("a", lim, now=170)
    assert not allowed and retry == 10           # window 120-180
    assert ratelimit.hit("b", lim, now=170)[0]   # other visitors unaffected
    assert ratelimit.hit("a", lim, now=181)[0]   # next window


@needs_db
def test_add_cafe_returns_429_with_retry_after(db):
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    for i in range(ratelimit.ADD_CAFE.limit):
        r = client.post("/cafes", json={"name": f"Pop-up {i}", "lat": 37.34 + i * 0.01, "lng": -121.89})
        assert r.status_code == 201, r.text
    r = client.post("/cafes", json={"name": "One too many", "lat": 37.5, "lng": -121.89})
    assert r.status_code == 429
    assert 0 < int(r.headers["retry-after"]) <= 3600
    assert "try again" in r.json()["detail"]


@needs_db
def test_speedtest_is_limited(db):
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    codes = [client.get("/speedtest/download", params={"bytes": 1000}).status_code
             for _ in range(ratelimit.SPEEDTEST.limit + 1)]
    assert codes[:-1] == [200] * ratelimit.SPEEDTEST.limit and codes[-1] == 429


@needs_db
def test_discovery_limit_counts_only_real_lookups(db, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    calls = []
    monkeypatch.setattr(discovery, "fetch_cafes", lambda bbox: calls.append(bbox) or [])
    monkeypatch.setattr(ratelimit, "DISCOVERY_PER_VISITOR", Limit("discovery", 1, 3600))

    search = lambda lat: client.get("/cafes", params={"lat": lat, "lng": -121.89, "radius_m": 500}).json()  # noqa: E731
    assert search(37.30)["discovery"]["status"] == "fetched"
    for _ in range(3):  # cached searches don't use the allowance
        assert search(37.30)["discovery"]["status"] == "cached"
    # A new area would need a lookup, but the allowance is used up: search still works.
    r = search(37.40)
    assert r["discovery"]["status"] == "limited" and r["results"] == []
    assert len(calls) == 1
    # The new area wasn't marked as checked, so it's fetched once allowed again.
    monkeypatch.setattr(ratelimit, "DISCOVERY_PER_VISITOR", Limit("discovery2", 5, 3600))
    assert search(37.40)["discovery"]["status"] == "fetched"
