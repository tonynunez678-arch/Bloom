"""Tools for the cafe seed list in db/seed/<city>_cafes.csv.

Build the SQL seed file from the CSV (cafes without coordinates are skipped):

    python -m scripts.cafes_csv build ../db/seed/san_jose_cafes.csv ../db/seed/cafes.sql

Fill in missing coordinates with OpenStreetMap's Nominatim geocoder (run this
where nominatim.openstreetmap.org is reachable, e.g. your own computer):

    python -m scripts.cafes_csv geocode ../db/seed/san_jose_cafes.csv

Geocoding respects Nominatim's usage policy: one request per second and an
identifying User-Agent. Check a few results on a map afterwards, since the
check-in rule only allows reports from within 50m of a cafe's pin.
"""
from __future__ import annotations

import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

FIELDS = ["name", "address", "neighborhood", "lat", "lng", "coord_source", "notes"]

# San Jose sits roughly within this box; anything outside it is a bad geocode.
SAN_JOSE_BBOX = (37.12, 37.47, -122.05, -121.58)  # min_lat, max_lat, min_lng, max_lng


def read_rows(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def has_coords(row: dict) -> bool:
    return bool(row.get("lat")) and bool(row.get("lng"))


def in_bbox(lat: float, lng: float, bbox=SAN_JOSE_BBOX) -> bool:
    return bbox[0] <= lat <= bbox[1] and bbox[2] <= lng <= bbox[3]


def _sql_str(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def build_sql(rows: list[dict], source_name: str) -> str:
    ready = [r for r in rows if has_coords(r)]
    pending = [r for r in rows if not has_coords(r)]
    lines = [
        f"-- Generated from {source_name} by api/scripts/cafes_csv.py. Do not edit by hand.",
        f"-- {len(ready)} cafes with coordinates; {len(pending)} waiting for geocoding.",
    ]
    for r in pending:
        lines.append(f"-- pending: {r['name']} ({r['address']})")
    if ready:
        lines.append("INSERT INTO cafes (name, address, location) VALUES")
        values = []
        for r in ready:
            lat, lng = float(r["lat"]), float(r["lng"])
            if not in_bbox(lat, lng):
                raise ValueError(f"{r['name']}: ({lat}, {lng}) is outside San Jose")
            values.append(f"  ({_sql_str(r['name'])}, {_sql_str(r['address'])}, "
                          f"ST_MakePoint({lng}, {lat})::geography)")
        lines.append(",\n".join(values) + ";")
    return "\n".join(lines) + "\n"


def nominatim_lookup(address: str) -> tuple[float, float] | None:
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": address, "format": "json", "limit": 1, "countrycodes": "us"})
    req = urllib.request.Request(url, headers={"User-Agent": "bloom-cafe-seed/0.1"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        results = json.load(resp)
    if not results:
        return None
    return float(results[0]["lat"]), float(results[0]["lon"])


def geocode(rows: list[dict], lookup=nominatim_lookup, delay: float = 1.0) -> list[str]:
    """Fill blank coordinates in place. Returns a log line per attempted row."""
    log = []
    for r in rows:
        if has_coords(r):
            continue
        # Nominatim matches better without suite/unit numbers.
        query = r["address"]
        for token in (" Ste ", " Unit ", " #"):
            if token in query:
                head, _, tail = query.partition(token)
                query = head + "," + tail.partition(",")[2]
        hit = lookup(query)
        if hit is None or not in_bbox(*hit):
            log.append(f"NOT FOUND  {r['name']} ({query})")
        else:
            r["lat"], r["lng"] = f"{hit[0]:.6f}", f"{hit[1]:.6f}"
            r["coord_source"] = "nominatim (unverified)"
            log.append(f"ok         {r['name']} -> {r['lat']}, {r['lng']}")
        time.sleep(delay)
    return log


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[0] == "build":
        src, out = Path(argv[1]), Path(argv[2])
        out.write_text(build_sql(read_rows(src), src.name), encoding="utf-8")
        print(f"Wrote {out}")
        return 0
    if len(argv) >= 2 and argv[0] == "geocode":
        src = Path(argv[1])
        rows = read_rows(src)
        for line in geocode(rows):
            print(line)
        write_rows(src, rows)
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
