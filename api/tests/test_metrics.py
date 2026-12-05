import os

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
CAFE = (37.3336, -121.8851)


@pytest.fixture
def db():
    from app.db import conn
    from conftest import apply_migrations
    with conn() as c:
        apply_migrations(c)
        c.execute("TRUNCATE photos, checkins, cafes, users, discovered_cells, rate_limits, request_timings "
                  "RESTART IDENTITY CASCADE")
        c.execute("""INSERT INTO cafes (name, location, source) VALUES
            ('Philz', ST_MakePoint(-121.8851, 37.3336)::geography, 'seed'),
            ('Found', ST_MakePoint(-121.8800, 37.3300)::geography, 'osm'),
            ('Added', ST_MakePoint(-121.8700, 37.3200)::geography, 'user')""")
    return conn


def client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def test_empty_database_gives_sensible_zeros(db):
    s = client().get("/metrics/summary").json()
    assert len(s["weekly"]) == 8 and all(w["checkins"] == 0 for w in s["weekly"])
    assert s["freshness"] == {"cafes_with_reports": 0, "median_age_hours": None, "share_reported_last_24h": 0.0}
    assert s["cafes"] == {"total": 3, "hand_picked": 1, "from_openstreetmap": 1, "added_by_users": 1, "with_any_report": 0}


def test_weekly_checkins_freshness_and_people(db):
    with db() as c:
        here = "ST_MakePoint(-121.8851, 37.3336)::geography"
        c.execute(f"""INSERT INTO checkins (cafe_id, location, device_id, created_at) VALUES
            (1, {here}, 'phone-a', now() - interval '1 hour'),
            (1, {here}, 'phone-a', now() - interval '2 hours'),
            (1, {here}, 'phone-b', now() - interval '3 hours'),
            (2, {here}, 'phone-c', now() - interval '3 days'),
            (2, {here}, 'phone-c', now() - interval '20 days')""")
    s = client().get("/metrics/summary").json()
    assert sum(w["checkins"] for w in s["weekly"]) == 5
    this_week = s["weekly"][-1]
    assert this_week["checkins"] >= 3 and this_week["active_people"] >= 2   # phone-a counted once
    # Newest report: cafe 1 one hour ago, cafe 2 three days ago -> median 36.5 h
    assert s["freshness"]["cafes_with_reports"] == 2
    assert s["freshness"]["median_age_hours"] == pytest.approx(36.5, abs=0.2)
    assert s["freshness"]["share_reported_last_24h"] == pytest.approx(1 / 3, abs=0.001)
    assert s["cafes"]["with_any_report"] == 2


def test_search_speed_is_recorded_and_split_by_discovery(db):
    c = client()
    for _ in range(3):
        c.get("/cafes", params={"lat": CAFE[0], "lng": CAFE[1], "radius_m": 1000})
    s = c.get("/metrics/summary").json()["search_speed"]
    # The first search looked up the area (stubbed in tests); the rest used saved cafes.
    assert s["new_area"]["searches"] == 1
    assert s["known_area"]["searches"] == 2
    assert s["known_area"]["p50_ms"] >= 0 and s["known_area"]["p95_ms"] >= s["known_area"]["p50_ms"]


def test_photo_tagging_counts(db):
    with db() as c:
        c.execute("""INSERT INTO photos (cafe_id, url, sha256, created_at, tagged_at, tags, tag_attempts) VALUES
            (1, 'a.jpg', 'a', now() - interval '60 seconds', now() - interval '50 seconds', '{}', 1),
            (1, 'b.jpg', 'b', now() - interval '60 seconds', now() - interval '30 seconds', '{}', 1),
            (1, 'c.jpg', 'c', now(), NULL, NULL, 0),
            (1, 'd.jpg', 'd', now(), NULL, NULL, 3),
            (1, 'demo', NULL, now(), now(), '{}', 0)""")   # demo rows without a hash are ignored
    p = client().get("/metrics/summary").json()["photos"]
    assert (p["tagged"], p["waiting"], p["failed"]) == (2, 1, 1)
    assert p["median_tagging_seconds"] == pytest.approx(20, abs=1)


def test_prune_drops_old_timings(db):
    from app import metrics
    with db() as c:
        c.execute("INSERT INTO request_timings (at, route, ms) VALUES (now() - interval '31 days', 'search', 5), (now(), 'search', 5)")
    assert metrics.prune() == 1
