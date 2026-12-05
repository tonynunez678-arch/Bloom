"""Place search (cities, neighborhoods, addresses) via Nominatim.

Nominatim is OpenStreetMap's geocoder. Its public server's usage policy
allows at most one request per second, requires an identifying User-Agent,
asks clients to cache results, and forbids search-as-you-type. So Bloom only
searches places when the user submits, caches results for 30 days, and
throttles to one lookup per second across all visitors.
https://operations.osmfoundation.org/policies/nominatim/

Results © OpenStreetMap contributors, ODbL.
"""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass

from .db import conn

log = logging.getLogger("bloom.places")

NOMINATIM_URL = os.environ.get("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
CACHE_FOR = "30 days"
TIMEOUT_S = 8
MIN_SPACING_S = 1.0   # Nominatim: at most one request per second, from all of Bloom
MAX_WAIT_S = 2.5      # how long a search waits for a free slot before giving up


class PlaceSearchError(RuntimeError):
    pass


@dataclass
class Place:
    name: str        # short label, e.g. "Willow Glen"
    detail: str      # the rest of the address, e.g. "San Jose, Santa Clara County, California"
    lat: float
    lng: float
    kind: str        # e.g. "suburb", "city", "house"


def normalize(q: str) -> str:
    return " ".join(q.lower().split())


def parse(payload: list) -> list[Place]:
    places = []
    for r in payload:
        label = r.get("display_name") or ""
        parts = [p.strip() for p in label.split(",") if p.strip()]
        name = r.get("name") or (parts[0] if parts else "")
        if not name:
            continue
        rest = [p for p in parts if p != name]
        # Drop the postcode and country from the detail line to keep it short.
        rest = [p for p in rest if not p.replace("-", "").isdigit() and p != "United States"]
        places.append(Place(name=name, detail=", ".join(rest[:3]), lat=float(r["lat"]), lng=float(r["lon"]),
                            kind=r.get("addresstype") or r.get("type") or "place"))
    return places


def fetch_nominatim(q: str, near: tuple[float, float] | None) -> list[Place]:
    params = {"q": q, "format": "jsonv2", "limit": 5, "addressdetails": 0}
    if near:
        # Prefer results around the user, without excluding the rest.
        lat, lng = near
        params["viewbox"] = f"{lng - 0.5},{lat + 0.5},{lng + 0.5},{lat - 0.5}"
        params["bounded"] = 0
    req = urllib.request.Request(f"{NOMINATIM_URL}?{urllib.parse.urlencode(params)}", headers={
        "User-Agent": "bloom-cafe-finder/0.1 (+https://github.com/tonynunez678-arch/Bloom)",
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return parse(json.load(resp))
    except urllib.error.HTTPError as e:
        raise PlaceSearchError(f"HTTP {e.code} {e.reason}") from e
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError) as e:
        raise PlaceSearchError(f"{type(e).__name__}: {e}") from e


# Swapped out in tests.
fetch_places = fetch_nominatim


def take_slot() -> bool:
    """Claim the right to call Nominatim now, if the last call was at least
    MIN_SPACING_S ago. Atomic across API processes."""
    with conn() as c:
        row = c.execute(
            """INSERT INTO throttles (name, last_at) VALUES ('nominatim', clock_timestamp())
               ON CONFLICT (name) DO UPDATE SET last_at = clock_timestamp()
                 WHERE throttles.last_at <= clock_timestamp() - make_interval(secs => %s)
               RETURNING last_at""", (MIN_SPACING_S,)).fetchone()
    return row is not None


def wait_for_slot() -> bool:
    deadline = time.monotonic() + MAX_WAIT_S
    while True:
        if take_slot():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.2)


def search_places(q: str, near: tuple[float, float] | None) -> tuple[list[Place], str]:
    """Returns (places, status). status: "ok" | "cached" | "busy" | "failed"."""
    key = normalize(q)
    with conn() as c:
        row = c.execute(
            f"SELECT results FROM place_search_cache WHERE query = %s AND fetched_at > now() - interval '{CACHE_FOR}'",
            (key,)).fetchone()
    if row:
        return [Place(**p) for p in row["results"]], "cached"
    # Wait briefly for a free slot rather than failing right away.
    if not wait_for_slot():
        return [], "busy"
    try:
        places = fetch_places(q, near)
    except PlaceSearchError as e:
        log.error("Place search failed for %r: %s", q, e)
        return [], "failed"
    with conn() as c:
        c.execute("""INSERT INTO place_search_cache (query, results) VALUES (%s, %s)
                     ON CONFLICT (query) DO UPDATE SET results = EXCLUDED.results, fetched_at = now()""",
                  (key, json.dumps([asdict(p) for p in places])))
    return places, "ok"
