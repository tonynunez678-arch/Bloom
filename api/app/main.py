import asyncio
import contextlib
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

from . import auth, discovery, garden, live, metrics, migrate, photos, places, ratelimit, reputation, scoring, speedtest
from .ratelimit import limiter
from .db import close_pool, conn


@asynccontextmanager
async def lifespan(_app):
    if os.environ.get("AUTO_MIGRATE", "on").lower() not in ("0", "off", "false"):
        migrate.apply_all()
    stop = asyncio.Event()
    listener = asyncio.create_task(live.listen_forever(stop)) if live.enabled() else None
    yield
    stop.set()
    if listener:
        listener.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await listener
    close_pool()


app = FastAPI(title="Bloom API", version="0.1.0", lifespan=lifespan)
app.include_router(speedtest.router)
app.include_router(photos.router)
app.include_router(auth.router)
app.include_router(garden.router)
app.include_router(live.router)
app.include_router(metrics.router)

MAX_CHECKIN_DISTANCE_M = 50
REPORT_LOOKBACK = timedelta(days=60)

ModeKey = Literal["focus", "idea", "connection", "slow"]
Availability = Literal["none", "few", "plenty"]


# --- Schemas ----------------------------------------------------------------

class CheckinIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    wifi_down_mbps: float | None = Field(default=None, ge=0)
    wifi_up_mbps: float | None = Field(default=None, ge=0)
    noise_db: float | None = Field(default=None, ge=0, le=140)
    device_id: str | None = None
    outlets: Availability | None = None
    seats: Availability | None = None


class NewCafeIn(BaseModel):
    """A cafe someone is standing in that Bloom doesn't know yet."""
    name: str = Field(min_length=2, max_length=80)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    address: str | None = Field(default=None, max_length=200)


# --- Helpers ----------------------------------------------------------------

def _load_reports(c, cafe_ids: list[int]):
    since = datetime.now(timezone.utc) - REPORT_LOOKBACK
    reports: dict[int, list[scoring.Report]] = {i: [] for i in cafe_ids}
    tag_sets: dict[int, list[scoring.PhotoTags]] = {i: [] for i in cafe_ids}
    if not cafe_ids:
        return reports, tag_sets
    rows = c.execute(
        """SELECT ch.cafe_id, ch.created_at, ch.wifi_down_mbps, ch.noise_db,
                  ch.outlets::text AS outlets, ch.seats::text AS seats,
                  COALESCE(u.reputation, %s) AS reputation
           FROM checkins ch LEFT JOIN users u ON u.id = ch.user_id
           WHERE ch.cafe_id = ANY(%s) AND ch.created_at >= %s""",
        (reputation.ANONYMOUS_WEIGHT, cafe_ids, since)).fetchall()
    for r in rows:
        cid = r.pop("cafe_id")
        reports[cid].append(scoring.Report(**r))
    rows = c.execute(
        "SELECT cafe_id, created_at, tags FROM photos "
        "WHERE cafe_id = ANY(%s) AND tags IS NOT NULL", (cafe_ids,)).fetchall()
    for r in rows:
        tag_sets[r["cafe_id"]].append(scoring.PhotoTags(r["created_at"], r["tags"]))
    return reports, tag_sets


def _attrs_json(result: scoring.MatchResult):
    return {
        name: {"value": None if a.value is None else round(a.value, 3),
               "confidence": round(a.confidence, 3),
               "raw": None if a.raw is None else round(a.raw, 1),
               "label": a.label}
        for name, a in result.attributes.items()
    }


# --- Routes -----------------------------------------------------------------

@app.get("/health")
def health():
    with conn() as c:
        c.execute("SELECT 1")
    return {"ok": True}


@app.get("/modes")
def modes():
    return [{"key": m.key, "name": m.name, "description": m.description,
             "weights": m.weights} for m in scoring.MODES.values()]


@app.get("/cafes", dependencies=[Depends(limiter(ratelimit.SEARCH))])
def search_cafes(request: Request, lat: float = Query(ge=-90, le=90), lng: float = Query(ge=-180, le=180),
                 mode: ModeKey = "focus", radius_m: int = Query(2000, gt=0, le=20000),
                 limit: int = Query(20, gt=0, le=100)):
    """Cafes within radius_m, ranked by how well they match the mode right now.

    Cafes in areas Bloom hasn't looked at recently are first fetched from
    OpenStreetMap. If that fails, the search still returns known cafes.
    """
    started = time.perf_counter()
    found = discovery.discover(lat, lng, radius_m, allow=lambda: ratelimit.allow_discovery(request))
    with conn() as c:
        cafes = c.execute(
            """SELECT cf.id, cf.name, cf.address, cf.source,
                      ST_Y(cf.location::geometry) AS lat, ST_X(cf.location::geometry) AS lng,
                      ST_Distance(cf.location, ST_MakePoint(%(lng)s, %(lat)s)::geography) AS distance_m,
                      ph.url AS photo_key
               FROM cafes cf
               LEFT JOIN LATERAL (
                   -- Newest real upload (uploads always have a hash).
                   SELECT url FROM photos p
                   WHERE p.cafe_id = cf.id AND p.sha256 IS NOT NULL
                   ORDER BY p.created_at DESC LIMIT 1) ph ON true
               WHERE ST_DWithin(cf.location, ST_MakePoint(%(lng)s, %(lat)s)::geography, %(r)s)""",
            {"lat": lat, "lng": lng, "r": radius_m}).fetchall()
        reports, tag_sets = _load_reports(c, [x["id"] for x in cafes])

    now = datetime.now(timezone.utc)
    results = []
    for cafe in cafes:
        m = scoring.score(reports[cafe["id"]], tag_sets[cafe["id"]], mode, now)
        key = cafe.pop("photo_key")
        results.append({**cafe, "distance_m": round(cafe["distance_m"]),
                        "photo_url": photos.photo_url(key) if key else None,
                        "score": m.score, "in_full_bloom": m.in_full_bloom,
                        "attributes": _attrs_json(m)})
    # Best match first; break ties by distance.
    results.sort(key=lambda r: (-r["score"], r["distance_m"]))
    metrics.record("search", (time.perf_counter() - started) * 1000, found.status)
    return {"mode": mode, "results": results[:limit],
            "discovery": {"status": found.status, "added": found.added}}


@app.get("/search", dependencies=[Depends(limiter(ratelimit.TEXT_SEARCH))])
def search(q: str = Query(min_length=2, max_length=100),
           lat: float | None = Query(None, ge=-90, le=90), lng: float | None = Query(None, ge=-180, le=180)):
    """The search box: cafes whose name matches (nearest first), and places
    (cities, neighborhoods, addresses) to move the map to."""
    near = (lat, lng) if lat is not None and lng is not None else None
    pattern = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    with conn() as c:
        if near:
            cafes = c.execute(
                """SELECT id, name, address, ST_Y(location::geometry) AS lat, ST_X(location::geometry) AS lng,
                          round(ST_Distance(location, ST_MakePoint(%s, %s)::geography)) AS distance_m
                   FROM cafes WHERE name ILIKE %s
                   ORDER BY location <-> ST_MakePoint(%s, %s)::geography LIMIT 8""",
                (near[1], near[0], pattern, near[1], near[0])).fetchall()
        else:
            cafes = c.execute(
                """SELECT id, name, address, ST_Y(location::geometry) AS lat, ST_X(location::geometry) AS lng,
                          NULL AS distance_m
                   FROM cafes WHERE name ILIKE %s ORDER BY name LIMIT 8""", (pattern,)).fetchall()
    found_places, status = places.search_places(q, near)
    return {"cafes": cafes, "places": [vars(p) for p in found_places], "places_status": status}


@app.get("/cafes/{cafe_id}")
def get_cafe(cafe_id: int, mode: ModeKey = "focus"):
    with conn() as c:
        cafe = c.execute(
            """SELECT id, name, address, source,
                      ST_Y(location::geometry) AS lat, ST_X(location::geometry) AS lng,
                      (SELECT url FROM photos p WHERE p.cafe_id = cafes.id AND p.sha256 IS NOT NULL
                       ORDER BY p.created_at DESC LIMIT 1) AS photo_key
               FROM cafes WHERE id = %s""", (cafe_id,)).fetchone()
        if cafe is None:
            raise HTTPException(404, "Cafe not found")
        reports, tag_sets = _load_reports(c, [cafe_id])
    m = scoring.score(reports[cafe_id], tag_sets[cafe_id], mode)
    key = cafe.pop("photo_key")
    return {**cafe, "photo_url": photos.photo_url(key) if key else None, "mode": mode, "score": m.score, "in_full_bloom": m.in_full_bloom,
            "attributes": _attrs_json(m), "report_count": len(reports[cafe_id])}


@app.post("/cafes", status_code=201, dependencies=[Depends(limiter(ratelimit.ADD_CAFE))])
def add_cafe(body: NewCafeIn):
    """Add a cafe that OpenStreetMap is missing, at the user's current location."""
    name = " ".join(body.name.split())
    with conn() as c:
        nearby = c.execute(
            """SELECT id, name FROM cafes
               WHERE ST_DWithin(location, ST_MakePoint(%s, %s)::geography, %s)""",
            (body.lng, body.lat, MAX_CHECKIN_DISTANCE_M)).fetchall()
        dup = next((r for r in nearby if discovery.same_name(r["name"], name)), None)
        if dup:
            raise HTTPException(409, detail={"message": f"{dup['name']} is already on Bloom.", "cafe_id": dup["id"]})
        row = c.execute(
            """INSERT INTO cafes (name, address, location, source)
               VALUES (%s, %s, ST_MakePoint(%s, %s)::geography, 'user')
               RETURNING id, name, address, source""",
            (name, body.address, body.lng, body.lat)).fetchone()
    return row


@app.post("/cafes/{cafe_id}/checkins", status_code=201, dependencies=[Depends(limiter(ratelimit.CHECKIN))])
def create_checkin(cafe_id: int, body: CheckinIn, user: dict | None = Depends(auth.current_user)):
    """Plant a bloom. The user must be within 50m of the cafe."""
    with conn() as c:
        row = c.execute(
            "SELECT ST_Distance(location, ST_MakePoint(%s, %s)::geography) AS d "
            "FROM cafes WHERE id = %s", (body.lng, body.lat, cafe_id)).fetchone()
        if row is None:
            raise HTTPException(404, "Cafe not found")
        if row["d"] > MAX_CHECKIN_DISTANCE_M:
            raise HTTPException(
                422, f"You need to be within {MAX_CHECKIN_DISTANCE_M}m of the cafe "
                     f"to check in (you're {round(row['d'])}m away).")
        new = c.execute(
            """INSERT INTO checkins (cafe_id, user_id, location, wifi_down_mbps, wifi_up_mbps,
                                     noise_db, device_id, outlets, seats)
               VALUES (%s, %s, ST_MakePoint(%s, %s)::geography, %s, %s, %s, %s, %s, %s)
               RETURNING id, created_at""",
            (cafe_id, user["id"] if user else None, body.lng, body.lat, body.wifi_down_mbps,
             body.wifi_up_mbps, body.noise_db, body.device_id, body.outlets,
             body.seats)).fetchone()
    return {**new, "cafe_id": cafe_id,
            "noise_band": None if body.noise_db is None else scoring.noise_band(body.noise_db).value}
