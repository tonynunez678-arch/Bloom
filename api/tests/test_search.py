import os

import pytest

from app import places
from app.places import Place, parse

NOMINATIM_SAMPLE = [
    {"lat": "37.3047", "lon": "-121.8991", "name": "Willow Glen", "addresstype": "suburb",
     "display_name": "Willow Glen, San Jose, Santa Clara County, California, 95125, United States"},
    {"lat": "37.3365", "lon": "-121.8909", "name": "", "type": "house",
     "display_name": "200, North 1st Street, San Jose, Santa Clara County, California, 95113, United States"},
]


def test_parse_nominatim():
    a, b = parse(NOMINATIM_SAMPLE)
    assert (a.name, a.detail, a.kind) == ("Willow Glen", "San Jose, Santa Clara County, California", "suburb")
    assert (a.lat, a.lng) == (37.3047, -121.8991)
    assert b.name == "200" and "North 1st Street" in b.detail  # address without a name


needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.db import conn
    from app.main import app
    from conftest import apply_migrations
    with conn() as c:
        apply_migrations(c)
        c.execute("TRUNCATE photos, checkins, cafes, users, discovered_cells, rate_limits, place_search_cache, throttles "
                  "RESTART IDENTITY CASCADE")
        c.execute("""INSERT INTO cafes (name, location) VALUES
            ('Philz Coffee', ST_MakePoint(-121.885099, 37.333597)::geography),
            ('Philz Coffee (Willow Glen)', ST_MakePoint(-121.9010769, 37.3079969)::geography),
            ('Nirvana Soul', ST_MakePoint(-121.887134, 37.331119)::geography),
            ('100% Beans_Bar', ST_MakePoint(-121.89, 37.33)::geography)""")
    return TestClient(app)


@needs_db
def test_search_finds_cafes_nearest_first_and_places(client, monkeypatch):
    calls = []
    monkeypatch.setattr(places, "fetch_places", lambda q, near: calls.append((q, near)) or parse(NOMINATIM_SAMPLE))
    r = client.get("/search", params={"q": "philz", "lat": 37.3075, "lng": -121.9005}).json()
    assert [c["name"] for c in r["cafes"]] == ["Philz Coffee (Willow Glen)", "Philz Coffee"]
    assert r["cafes"][0]["distance_m"] < 200
    assert r["places"][0]["name"] == "Willow Glen" and r["places_status"] == "ok"
    assert calls == [("philz", (37.3075, -121.9005))]


@needs_db
def test_place_results_are_cached(client, monkeypatch):
    calls = []
    monkeypatch.setattr(places, "fetch_places", lambda q, near: calls.append(q) or parse(NOMINATIM_SAMPLE))
    client.get("/search", params={"q": "Willow Glen"})
    r = client.get("/search", params={"q": "  willow   GLEN "}).json()
    assert r["places_status"] == "cached" and r["places"][0]["name"] == "Willow Glen"
    assert calls == ["Willow Glen"]


@needs_db
def test_wildcards_in_the_query_are_literal(client):
    assert [c["name"] for c in client.get("/search", params={"q": "100%"}).json()["cafes"]] == ["100% Beans_Bar"]
    # As a wildcard, "_" would match the "n" in "Beans"; it must only match a literal "_".
    assert client.get("/search", params={"q": "ea_s"}).json()["cafes"] == []


@needs_db
def test_place_search_failure_still_returns_cafes(client, monkeypatch):
    def down(q, near):
        raise places.PlaceSearchError("HTTP 503 Service Unavailable")
    monkeypatch.setattr(places, "fetch_places", down)
    r = client.get("/search", params={"q": "nirvana"}).json()
    assert [c["name"] for c in r["cafes"]] == ["Nirvana Soul"]
    assert r["places"] == [] and r["places_status"] == "failed"


@needs_db
def test_back_to_back_place_searches_wait_their_turn(client, monkeypatch):
    import time
    sent = []
    monkeypatch.setattr(places, "fetch_places", lambda q, near: sent.append(time.monotonic()) or [Place("X", "", 37.0, -121.0, "city")])
    statuses = [client.get("/search", params={"q": f"town {i}"}).json()["places_status"] for i in range(3)]
    assert statuses == ["ok", "ok", "ok"]
    # At least a full second between lookups, whatever the clock says.
    assert all(b - a >= 0.95 for a, b in zip(sent, sent[1:])), [round(b - a, 3) for a, b in zip(sent, sent[1:])]


@needs_db
def test_place_search_gives_up_when_the_second_stays_busy(client, monkeypatch):
    monkeypatch.setattr(places, "take_slot", lambda: False)
    monkeypatch.setattr(places, "MAX_WAIT_S", 0.3)
    assert client.get("/search", params={"q": "busy town"}).json()["places_status"] == "busy"


def test_query_length_is_validated():
    from fastapi.testclient import TestClient
    from app.main import app
    assert TestClient(app).get("/search", params={"q": "a"}).status_code == 422
