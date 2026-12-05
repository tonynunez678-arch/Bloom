"""Find cafes near a search from OpenStreetMap and add them to the database.

The map is split into a grid of cells. When someone searches, every cell the
search touches that hasn't been fetched in the last REFRESH_AFTER is fetched
from the Overpass API in a single bounding-box query. Cafes are matched to
existing ones (by OpenStreetMap ID, or by name and distance for hand-added
cafes) so nothing is duplicated.

Cells are claimed atomically before fetching, so two simultaneous searches
don't both hit Overpass. If the fetch fails, search carries on with the
cafes already known, and the area is retried after RETRY_AFTER_FAILURE.

Cafe data © OpenStreetMap contributors, available under the Open Database
License (ODbL). The app must show that attribution.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from difflib import SequenceMatcher

from .db import conn

log = logging.getLogger("bloom.discovery")

CELL_DEG = 0.02
REFRESH_AFTER = "30 days"
# Above this radius we only search cafes we already know (a 20 km search
# would mean hundreds of cells).
MAX_DISCOVERY_RADIUS_M = 5000
MAX_CELLS = 64
# Public Overpass servers, tried in order until one answers. OVERPASS_URL
# (comma-separated) overrides the list, e.g. with a self-hosted server.
OVERPASS_URLS = [u.strip() for u in os.environ.get("OVERPASS_URL", ",".join([
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
])).split(",") if u.strip()]
# How long Overpass may spend on the query, how long we wait for one server,
# and the most a search will wait in total. The first search in a new area
# can be slow; later ones use the saved cafes. After a failure the area is
# retried after RETRY_AFTER_FAILURE.
OVERPASS_QUERY_TIMEOUT_S = 25
OVERPASS_HTTP_TIMEOUT_S = 30
OVERPASS_TOTAL_BUDGET_S = 45
RETRY_AFTER_FAILURE = "10 minutes"
# Treat a hand-added cafe and an OpenStreetMap cafe as the same place when
# they're this close and their names match.
MATCH_DISTANCE_M = 80


@dataclass
class OsmCafe:
    osm_type: str
    osm_id: int
    name: str
    lat: float
    lng: float
    address: str | None


# --- Grid -------------------------------------------------------------------

def cells_for(lat: float, lng: float, radius_m: float) -> list[tuple[int, int]]:
    """Grid cells overlapping the square around a search circle."""
    dlat = radius_m / 111_320
    dlng = radius_m / (111_320 * max(math.cos(math.radians(lat)), 0.01))
    lat0, lat1 = math.floor((lat - dlat) / CELL_DEG), math.floor((lat + dlat) / CELL_DEG)
    lng0, lng1 = math.floor((lng - dlng) / CELL_DEG), math.floor((lng + dlng) / CELL_DEG)
    return [(a, b) for a in range(lat0, lat1 + 1) for b in range(lng0, lng1 + 1)]


def bbox_of(cells: list[tuple[int, int]]) -> tuple[float, float, float, float]:
    """(south, west, north, east) covering the cells."""
    lats = [c[0] for c in cells]
    lngs = [c[1] for c in cells]
    return (round(min(lats) * CELL_DEG, 6), round(min(lngs) * CELL_DEG, 6),
            round((max(lats) + 1) * CELL_DEG, 6), round((max(lngs) + 1) * CELL_DEG, 6))


# --- Overpass ---------------------------------------------------------------

def overpass_query(bbox: tuple[float, float, float, float]) -> str:
    s, w, n, e = bbox
    return (f"[out:json][timeout:{OVERPASS_QUERY_TIMEOUT_S}];"
            f'(node["amenity"="cafe"]["name"]({s},{w},{n},{e});'
            f'way["amenity"="cafe"]["name"]({s},{w},{n},{e}););'
            "out center tags;")


def format_address(tags: dict) -> str | None:
    street = " ".join(p for p in (tags.get("addr:housenumber"), tags.get("addr:street")) if p)
    city = tags.get("addr:city")
    zip_ = tags.get("addr:postcode")
    tail = " ".join(p for p in ((f"{city}, {tags['addr:state']}" if city and tags.get("addr:state") else city), zip_) if p)
    parts = [p for p in (street, tail) if p]
    return ", ".join(parts) or None


class OverpassError(RuntimeError):
    pass


def parse_overpass(payload: dict) -> list[OsmCafe]:
    # A busy server often answers 200 OK with a "remark" and no (or partial)
    # results instead of an error status. Treat that as a failure; otherwise
    # the area would be saved as having no cafes.
    remark = payload.get("remark") or ""
    if remark and any(w in remark.lower() for w in ("error", "timed out", "out of memory", "abort")):
        raise OverpassError(f"Overpass reported: {remark[:200]}")
    if "elements" not in payload:
        raise OverpassError("Overpass response had no elements list")
    cafes = []
    for el in payload.get("elements", []):
        tags = el.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        if el["type"] == "node":
            lat, lng = el.get("lat"), el.get("lon")
        else:  # ways come back with a computed center
            center = el.get("center") or {}
            lat, lng = center.get("lat"), center.get("lon")
        if lat is None or lng is None:
            continue
        cafes.append(OsmCafe(el["type"], int(el["id"]), name, float(lat), float(lng), format_address(tags)))
    return cafes


def fetch_from(url: str, bbox: tuple[float, float, float, float], timeout: float) -> list[OsmCafe]:
    data = urllib.parse.urlencode({"data": overpass_query(bbox)}).encode()
    req = urllib.request.Request(url, data=data, headers={
        "User-Agent": "bloom-cafe-finder/0.1 (+https://github.com/tonynunez678-arch/Bloom)",
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read(300).decode("utf-8", "replace").strip().replace("\n", " ")
        raise OverpassError(f"HTTP {e.code} {e.reason}: {detail[:200]}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise OverpassError(f"{type(e).__name__}: {e}") from e
    try:
        payload = json.loads(body)
    except ValueError as e:
        raise OverpassError(f"Not JSON (starts {body[:80]!r})") from e
    return parse_overpass(payload)


def fetch_overpass(bbox: tuple[float, float, float, float]) -> list[OsmCafe]:
    """Try each Overpass server in turn. Raises OverpassError if all fail."""
    deadline = time.monotonic() + OVERPASS_TOTAL_BUDGET_S
    errors = []
    for url in OVERPASS_URLS:
        remaining = deadline - time.monotonic()
        if remaining < 3:
            errors.append(f"{url}: skipped, out of time")
            break
        try:
            return fetch_from(url, bbox, min(OVERPASS_HTTP_TIMEOUT_S, remaining))
        except OverpassError as e:
            log.warning("Overpass server %s failed: %s", url, e)
            errors.append(f"{url}: {e}")
    raise OverpassError("; ".join(errors))


# Swapped out in tests.
fetch_cafes = fetch_overpass


# --- Matching ---------------------------------------------------------------

_GENERIC = {"the", "cafe", "café", "coffee", "co", "company", "roasters", "roastery", "and",
            "house", "shop", "bar", "tea", "teas", "sweets", "bakery"}


def name_key(name: str) -> str:
    """Lowercase, drop punctuation, branch suffixes like "(Downtown)", and generic words."""
    name = re.sub(r"\(.*?\)", " ", name.lower()).replace("&", " ")
    words = re.findall(r"[a-z0-9à-ÿ]+", name)
    core = [w for w in words if w not in _GENERIC]
    return " ".join(core or words)


def same_name(a: str, b: str) -> bool:
    ka, kb = name_key(a), name_key(b)
    if not ka or not kb:
        return False
    return ka == kb or ka in kb or kb in ka or SequenceMatcher(None, ka, kb).ratio() >= 0.8


# --- Discovery --------------------------------------------------------------

@dataclass
class DiscoveryResult:
    # skipped: search too wide; cached: area checked recently; fetched: looked
    # it up now; failed: lookup failed now or recently (retrying later);
    # partial: most of the area is loaded but part of it failed recently;
    # limited: too many lookups (rate limit)
    status: str
    added: int = 0
    linked: int = 0


def claim_stale_cells(c, cells: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Mark stale or new cells as being fetched now. Returns the cells we claimed."""
    rows = c.execute(
        f"""INSERT INTO discovered_cells (cell_lat, cell_lng, fetched_at)
            SELECT * FROM unnest(%s::int[], %s::int[]), (SELECT now()) t
            ON CONFLICT (cell_lat, cell_lng) DO UPDATE SET fetched_at = now()
              WHERE discovered_cells.fetched_at < now() - interval '{REFRESH_AFTER}'
            RETURNING cell_lat, cell_lng""",
        ([a for a, _ in cells], [b for _, b in cells])).fetchall()
    return [(r["cell_lat"], r["cell_lng"]) for r in rows]


def back_off_cells(c, cells: list[tuple[int, int]], error: str) -> None:
    """After a failed fetch, make the cells look stale again RETRY_AFTER_FAILURE from now."""
    c.execute(f"""UPDATE discovered_cells
                  SET fetched_at = now() - interval '{REFRESH_AFTER}' + interval '{RETRY_AFTER_FAILURE}',
                      cafe_count = NULL, last_error = %s
                  WHERE (cell_lat, cell_lng) IN (SELECT * FROM unnest(%s::int[], %s::int[]))""",
              (error[:1000], [a for a, _ in cells], [b for _, b in cells]))


def recently_failed(c, cells: list[tuple[int, int]]) -> int:
    """How many of these cells are waiting to retry after a failed lookup."""
    return c.execute(
        """SELECT count(*) AS failed FROM discovered_cells
           WHERE last_error IS NOT NULL
             AND (cell_lat, cell_lng) IN (SELECT * FROM unnest(%s::int[], %s::int[]))""",
        ([a for a, _ in cells], [b for _, b in cells])).fetchone()["failed"]


def unclaim_cells(c, cells: list[tuple[int, int]]) -> None:
    """Give claimed cells back (mark them stale) so a later search fetches them."""
    c.execute(f"""UPDATE discovered_cells SET fetched_at = now() - interval '{REFRESH_AFTER}' - interval '1 second'
                  WHERE (cell_lat, cell_lng) IN (SELECT * FROM unnest(%s::int[], %s::int[]))""",
              ([a for a, _ in cells], [b for _, b in cells]))


def save_cafes(c, found: list[OsmCafe]) -> tuple[int, int]:
    """Insert new cafes and link hand-added ones. Returns (added, linked)."""
    added = linked = 0
    for cafe in found:
        exists = c.execute(
            "UPDATE cafes SET osm_seen_at = now() WHERE osm_type = %s AND osm_id = %s RETURNING id",
            (cafe.osm_type, cafe.osm_id)).fetchone()
        if exists:
            continue
        # A hand-added cafe at the same spot with the same name is the same place.
        nearby = c.execute(
            """SELECT id, name FROM cafes
               WHERE osm_id IS NULL
                 AND ST_DWithin(location, ST_MakePoint(%s, %s)::geography, %s)""",
            (cafe.lng, cafe.lat, MATCH_DISTANCE_M)).fetchall()
        match = next((r for r in nearby if same_name(r["name"], cafe.name)), None)
        if match:
            c.execute("UPDATE cafes SET osm_type = %s, osm_id = %s, osm_seen_at = now() WHERE id = %s",
                      (cafe.osm_type, cafe.osm_id, match["id"]))
            linked += 1
            continue
        row = c.execute(
            """INSERT INTO cafes (name, address, location, source, osm_type, osm_id, osm_seen_at)
               VALUES (%s, %s, ST_MakePoint(%s, %s)::geography, 'osm', %s, %s, now())
               ON CONFLICT (osm_type, osm_id) WHERE osm_id IS NOT NULL DO NOTHING
               RETURNING id""",
            (cafe.name, cafe.address, cafe.lng, cafe.lat, cafe.osm_type, cafe.osm_id)).fetchone()
        added += row is not None
    return added, linked


def discover(lat: float, lng: float, radius_m: float,
             allow: Callable[[], bool] = lambda: True) -> DiscoveryResult:
    """`allow` is asked only when OpenStreetMap actually needs to be queried
    (rate limiting); if it says no, the search uses the cafes already known."""
    if radius_m > MAX_DISCOVERY_RADIUS_M:
        return DiscoveryResult("skipped")
    cells = cells_for(lat, lng, radius_m)
    if len(cells) > MAX_CELLS:
        return DiscoveryResult("skipped")

    with conn() as c:
        claimed = claim_stale_cells(c, cells)
        if not claimed:
            # Say so if part of this area is waiting to retry after a failure,
            # rather than quietly showing fewer cafes.
            failed = recently_failed(c, cells)
            if failed == 0:
                return DiscoveryResult("cached")
            return DiscoveryResult("failed" if failed == len(cells) else "partial")
    if not allow():
        with conn() as c:
            unclaim_cells(c, claimed)
        return DiscoveryResult("limited")

    # No database connection is held during the network call.
    try:
        found = fetch_cafes(bbox_of(claimed))
    except Exception as e:
        log.error("OpenStreetMap lookup failed for %s cells: %s", len(claimed), e)
        with conn() as c:
            back_off_cells(c, claimed, f"{type(e).__name__}: {e}")
        return DiscoveryResult("failed")

    with conn() as c:
        added, linked = save_cafes(c, found)
        c.execute("UPDATE discovered_cells SET cafe_count = %s, last_error = NULL WHERE (cell_lat, cell_lng) IN "
                  "(SELECT * FROM unnest(%s::int[], %s::int[]))",
                  (len(found), [a for a, _ in claimed], [b for _, b in claimed]))
    log.info("discovered %s cafes (%s new, %s linked) in %s cells", len(found), added, linked, len(claimed))
    return DiscoveryResult("fetched", added, linked)
