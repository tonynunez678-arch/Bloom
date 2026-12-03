from pathlib import Path

import pytest

from scripts.cafes_csv import build_sql, geocode, in_bbox, read_rows

ROOT = Path(__file__).resolve().parents[2]
CSV = ROOT / "db/seed/san_jose_cafes.csv"


def test_san_jose_csv_coordinates_are_in_san_jose():
    rows = read_rows(CSV)
    assert len(rows) >= 10
    for r in rows:
        if r["lat"]:
            assert in_bbox(float(r["lat"]), float(r["lng"])), r["name"]


def test_committed_sql_matches_csv():
    """db/seed/cafes.sql must be regenerated whenever the CSV changes."""
    assert (ROOT / "db/seed/cafes.sql").read_text() == build_sql(read_rows(CSV), CSV.name)


def test_build_sql_escapes_quotes_and_skips_pending():
    rows = [
        {"name": "Roy's", "address": "1 A St", "lat": "37.3", "lng": "-121.9"},
        {"name": "Later", "address": "2 B St", "lat": "", "lng": ""},
    ]
    sql = build_sql(rows, "x.csv")
    assert "'Roy''s'" in sql
    assert "-- pending: Later (2 B St)" in sql
    assert "ST_MakePoint(-121.9, 37.3)" in sql


def test_build_sql_rejects_coordinates_outside_san_jose():
    with pytest.raises(ValueError):
        build_sql([{"name": "X", "address": "", "lat": "40.7", "lng": "-74.0"}], "x.csv")


def test_geocode_fills_blanks_strips_suite_and_rejects_far_hits():
    rows = [
        {"name": "A", "address": "10 Main St Ste 5, San Jose, CA 95113", "lat": "", "lng": ""},
        {"name": "B", "address": "20 Far Rd, San Jose, CA", "lat": "", "lng": ""},
        {"name": "C", "address": "done", "lat": "37.3", "lng": "-121.9"},
    ]
    seen = []

    def fake_lookup(q):
        seen.append(q)
        return (37.33, -121.88) if q.startswith("10") else (40.7, -74.0)

    log = geocode(rows, lookup=fake_lookup, delay=0)
    assert seen == ["10 Main St, San Jose, CA 95113", "20 Far Rd, San Jose, CA"]
    assert rows[0]["lat"] == "37.330000"
    assert rows[1]["lat"] == ""
    assert log[1].startswith("NOT FOUND")
