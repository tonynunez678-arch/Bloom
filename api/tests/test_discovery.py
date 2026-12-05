import json
import os
from pathlib import Path

import pytest

from app import discovery
from app.discovery import (
    CELL_DEG, bbox_of, cells_for, format_address, name_key, overpass_query, parse_overpass, same_name,
)

SAMPLE = json.loads((Path(__file__).parent / "fixtures/overpass_downtown_sj.json").read_text())
SJSU = (37.3352, -121.8811)


# --- Pure helpers -----------------------------------------------------------

def test_cells_cover_the_search_circle():
    cells = cells_for(*SJSU, 3000)
    s, w, n, e = bbox_of(cells)
    # The bounding box must contain the whole 3 km circle.
    assert s <= SJSU[0] - 3000 / 111_320 and n >= SJSU[0] + 3000 / 111_320
    assert w <= SJSU[1] - 0.034 and e >= SJSU[1] + 0.034
    assert len(cells) <= 25
    assert all(isinstance(a, int) and isinstance(b, int) for a, b in cells)


def test_small_search_is_one_or_few_cells():
    assert 1 <= len(cells_for(*SJSU, 100)) <= 4


def test_bbox_of_single_cell():
    assert bbox_of([(1866, -6095)]) == (round(1866 * CELL_DEG, 6), round(-6095 * CELL_DEG, 6),
                                        round(1867 * CELL_DEG, 6), round(-6094 * CELL_DEG, 6))


def test_query_asks_for_named_cafe_nodes_and_ways():
    q = overpass_query((37.3, -121.9, 37.4, -121.8))
    assert '[out:json]' in q and 'out center tags;' in q
    assert 'node["amenity"="cafe"]["name"](37.3,-121.9,37.4,-121.8)' in q
    assert 'way["amenity"="cafe"]["name"]' in q


def test_parse_overpass():
    cafes = {c.name: c for c in parse_overpass(SAMPLE)}
    # Unnamed cafes and ways without a center are skipped.
    assert set(cafes) == {"Philz Coffee", "Nirvana Soul Coffee", "Sample Bean Bar", "Brand New Boba"}
    assert cafes["Sample Bean Bar"].osm_type == "way"
    assert (cafes["Sample Bean Bar"].lat, cafes["Sample Bean Bar"].lng) == (37.335, -121.883)
    assert cafes["Philz Coffee"].address == "118 Paseo de San Antonio, San Jose, CA 95112"
    assert cafes["Brand New Boba"].address is None


def test_busy_server_remark_is_a_failure_not_an_empty_area():
    busy = {"elements": [], "remark": "runtime error: Query timed out in \"query\" at line 1 after 25 seconds."}
    with pytest.raises(discovery.OverpassError, match="timed out"):
        parse_overpass(busy)
    with pytest.raises(discovery.OverpassError):
        parse_overpass({"remark": "something odd"})  # no elements at all
    # A harmless remark with results is fine.
    assert parse_overpass({**SAMPLE, "remark": "note: data is a few minutes old"})


def test_fetch_falls_back_to_the_next_server(monkeypatch):
    tried = []

    def fake_fetch_from(url, bbox, timeout):
        tried.append(url)
        if len(tried) == 1:
            raise discovery.OverpassError("HTTP 429 Too Many Requests")
        return parse_overpass(SAMPLE)

    monkeypatch.setattr(discovery, "fetch_from", fake_fetch_from)
    monkeypatch.setattr(discovery, "OVERPASS_URLS", ["https://a.example/api", "https://b.example/api"])
    assert len(discovery.fetch_overpass((37.3, -121.9, 37.4, -121.8))) == 4
    assert tried == ["https://a.example/api", "https://b.example/api"]


def test_fetch_reports_every_server_error(monkeypatch):
    def always_fail(url, bbox, timeout):
        raise discovery.OverpassError(f"down ({url})")
    monkeypatch.setattr(discovery, "fetch_from", always_fail)
    monkeypatch.setattr(discovery, "OVERPASS_URLS", ["https://a.example/api", "https://b.example/api"])
    with pytest.raises(discovery.OverpassError, match="a.example.*b.example"):
        discovery.fetch_overpass((37.3, -121.9, 37.4, -121.8))


def test_format_address_partial():
    assert format_address({"addr:street": "Lincoln Ave", "addr:city": "San Jose"}) == "Lincoln Ave, San Jose"
    assert format_address({}) is None


@pytest.mark.parametrize("a,b,same", [
    ("Nirvana Soul", "Nirvana Soul Coffee", True),
    ("Voyager Craft Coffee (Downtown)", "Voyager Craft Coffee", True),
    ("Roy's Station Coffee & Tea", "Roy's Station", True),
    ("Lacàphê", "Lacàphê", True),
    ("Philz Coffee", "Peet's Coffee", False),
    ("Academic Coffee", "Con Azucar Cafe", False),
    ("Coffee", "Starbucks", False),
])
def test_same_name(a, b, same):
    assert same_name(a, b) is same


def test_name_key_drops_generic_words():
    assert name_key("The Coffee & Water Lab") == "water lab"


# --- With a database ---------------------------------------------------------

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture
def db():
    from app.db import conn
    from conftest import apply_migrations
    with conn() as c:
        apply_migrations(c)
        c.execute("TRUNCATE photos, checkins, cafes, users, discovered_cells, rate_limits, place_search_cache, request_timings RESTART IDENTITY CASCADE")
        # Two hand-picked cafes as in the San Jose seed.
        c.execute("""INSERT INTO cafes (name, address, location) VALUES
            ('Philz Coffee', '118 Paseo de San Antonio Walk', ST_MakePoint(-121.885099, 37.333597)::geography),
            ('Nirvana Soul', '315 S 1st St', ST_MakePoint(-121.887134, 37.331119)::geography)""")
    yield conn


@pytest.fixture
def overpass(monkeypatch):
    calls = []

    def fake(bbox):
        calls.append(bbox)
        return parse_overpass(SAMPLE)

    monkeypatch.setattr(discovery, "fetch_cafes", fake)
    return calls


@needs_db
def test_discover_adds_new_cafes_and_links_hand_picked_ones(db, overpass):
    r = discovery.discover(*SJSU, 2000)
    assert (r.status, r.added, r.linked) == ("fetched", 2, 2)
    with db() as c:
        rows = {x["name"]: x for x in c.execute("SELECT name, source, osm_type, osm_id FROM cafes").fetchall()}
    assert set(rows) == {"Philz Coffee", "Nirvana Soul", "Sample Bean Bar", "Brand New Boba"}
    assert rows["Philz Coffee"]["source"] == "seed" and rows["Philz Coffee"]["osm_id"] == 1001
    assert rows["Nirvana Soul"]["osm_id"] == 1002  # kept its hand-picked name
    assert rows["Sample Bean Bar"]["source"] == "osm" and rows["Sample Bean Bar"]["osm_type"] == "way"


@needs_db
def test_second_search_uses_cache_and_stale_cells_refresh(db, overpass):
    discovery.discover(*SJSU, 2000)
    assert discovery.discover(*SJSU, 2000).status == "cached"
    assert len(overpass) == 1
    with db() as c:
        c.execute("UPDATE discovered_cells SET fetched_at = now() - interval '31 days'")
    r = discovery.discover(*SJSU, 2000)
    assert (r.status, r.added) == ("fetched", 0)  # same cafes, no duplicates
    with db() as c:
        assert c.execute("SELECT count(*) AS n FROM cafes").fetchone()["n"] == 4


@needs_db
def test_failed_fetch_is_retried_next_time(db, monkeypatch):
    def boom(bbox):
        raise TimeoutError("overpass is slow today")
    monkeypatch.setattr(discovery, "fetch_cafes", boom)
    assert discovery.discover(*SJSU, 2000).status == "failed"
    with db() as c:
        assert "slow today" in c.execute("SELECT max(last_error) AS e FROM discovered_cells").fetchone()["e"]
    monkeypatch.setattr(discovery, "fetch_cafes", lambda bbox: parse_overpass(SAMPLE))
    # Backing off: searches right after a failure don't wait on Overpass again,
    # but still report the failure instead of looking like a normal result.
    assert discovery.discover(*SJSU, 2000).status == "failed"
    with db() as c:
        c.execute("UPDATE discovered_cells SET fetched_at = fetched_at - interval '11 minutes'")
    assert discovery.discover(*SJSU, 2000).status == "fetched"
    with db() as c:
        assert c.execute("SELECT count(*) AS n FROM discovered_cells WHERE last_error IS NOT NULL").fetchone()["n"] == 0


@needs_db
def test_huge_radius_skips_discovery(db, overpass):
    assert discovery.discover(*SJSU, 15000).status == "skipped"
    assert overpass == []


@needs_db
def test_search_endpoint_includes_discovered_cafes(db, overpass):
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    body = client.get("/cafes", params={"lat": SJSU[0], "lng": SJSU[1], "radius_m": 2000}).json()
    assert body["discovery"] == {"status": "fetched", "added": 2}
    by_name = {c["name"]: c for c in body["results"]}
    assert by_name["Brand New Boba"]["source"] == "osm"
    assert by_name["Philz Coffee"]["source"] == "seed"
    # New cafes have no reports yet, so they sit at the neutral score.
    assert by_name["Brand New Boba"]["score"] == 50.0


@needs_db
def test_add_missing_cafe(db):
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    here = {"lat": 37.3400, "lng": -121.8900}
    r = client.post("/cafes", json={"name": "  Tiny   Pop-up Cafe ", **here})
    assert r.status_code == 201
    assert r.json()["name"] == "Tiny Pop-up Cafe" and r.json()["source"] == "user"
    # Same name at the same spot is a duplicate.
    dup = client.post("/cafes", json={"name": "Tiny Pop-up", **here})
    assert dup.status_code == 409 and dup.json()["detail"]["cafe_id"] == r.json()["id"]
    # A different cafe next door is fine.
    assert client.post("/cafes", json={"name": "Other Place", **here}).status_code == 201
    assert client.post("/cafes", json={"name": "x", **here}).status_code == 422


@needs_db
def test_partly_failed_area_reports_partial_not_failed(db, overpass):
    discovery.discover(*SJSU, 2000)  # whole area loaded
    with db() as c:
        c.execute("""UPDATE discovered_cells SET last_error = 'HTTP 504', fetched_at = now() - interval '29 days 23 hours'
                     WHERE ctid = (SELECT ctid FROM discovered_cells LIMIT 1)""")
    assert discovery.discover(*SJSU, 2000).status == "partial"
    with db() as c:
        c.execute("UPDATE discovered_cells SET last_error = 'HTTP 504'")
    assert discovery.discover(*SJSU, 2000).status == "failed"
