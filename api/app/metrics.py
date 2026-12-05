"""Growth Rings: how Bloom is doing, from the design doc's metrics list.

All numbers are totals; nothing identifies a person. Search timings are
recorded as samples (kept RETENTION_DAYS); everything else is computed from
existing tables when the summary is requested.

Photo-tagging *accuracy* needs hand-labeled photos, so it isn't computed
here; see scripts/eval_tagger.py.
"""
from __future__ import annotations

import logging
import os

from fastapi import APIRouter

from .db import conn

log = logging.getLogger("bloom.metrics")
router = APIRouter(tags=["metrics"])

ENABLED = os.environ.get("METRICS", "on").lower() not in ("0", "off", "false")
RETENTION_DAYS = 30
WEEKS = 8


def record(route: str, ms: float, discovery: str | None = None) -> None:
    """Best effort: a failure here never breaks the request being timed."""
    if not ENABLED:
        return
    try:
        with conn() as c:
            c.execute("INSERT INTO request_timings (route, ms, discovery) VALUES (%s, %s, %s)",
                      (route, round(ms, 2), discovery))
    except Exception:
        log.exception("couldn't record timing")


def prune() -> int:
    with conn() as c:
        return c.execute(f"DELETE FROM request_timings WHERE at < now() - interval '{RETENTION_DAYS} days'").rowcount


def summary() -> dict:
    with conn() as c:
        weekly = c.execute(
            f"""WITH weeks AS (
                    SELECT generate_series(date_trunc('week', now()) - interval '{WEEKS - 1} weeks',
                                           date_trunc('week', now()), interval '1 week') AS week)
                SELECT to_char(w.week, 'YYYY-MM-DD') AS week,
                       count(ch.id) AS checkins,
                       count(DISTINCT coalesce('u' || ch.user_id::text, 'd' || ch.device_id)) AS active_people
                FROM weeks w
                LEFT JOIN checkins ch ON ch.created_at >= w.week AND ch.created_at < w.week + interval '1 week'
                GROUP BY w.week ORDER BY w.week""").fetchall()

        fresh = c.execute(
            """WITH latest AS (
                   SELECT cafe_id, max(created_at) AS last_at FROM checkins
                   WHERE created_at > now() - interval '60 days' GROUP BY cafe_id)
               SELECT count(*) AS cafes_with_reports,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM now() - last_at) / 3600)
                        AS median_age_hours,
                      count(*) FILTER (WHERE last_at > now() - interval '24 hours') AS reported_last_24h
               FROM latest""").fetchone()

        speed = c.execute(
            """SELECT CASE WHEN discovery = 'fetched' THEN 'new_area' ELSE 'known_area' END AS kind,
                      count(*) AS searches,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY ms) AS p50_ms,
                      percentile_cont(0.95) WITHIN GROUP (ORDER BY ms) AS p95_ms
               FROM request_timings WHERE route = 'search' AND at > now() - interval '7 days'
               GROUP BY 1""").fetchall()

        photos = c.execute(
            """SELECT count(*) FILTER (WHERE tagged_at IS NOT NULL) AS tagged,
                      count(*) FILTER (WHERE tagged_at IS NULL AND tag_attempts < 3) AS waiting,
                      count(*) FILTER (WHERE tagged_at IS NULL AND tag_attempts >= 3) AS failed,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM tagged_at - created_at))
                        FILTER (WHERE tagged_at IS NOT NULL) AS median_tagging_seconds
               FROM photos WHERE sha256 IS NOT NULL""").fetchone()

        cafes = c.execute(
            """SELECT count(*) AS total,
                      count(*) FILTER (WHERE source = 'seed') AS hand_picked,
                      count(*) FILTER (WHERE source = 'osm') AS from_openstreetmap,
                      count(*) FILTER (WHERE source = 'user') AS added_by_users,
                      count(*) FILTER (WHERE EXISTS (SELECT 1 FROM checkins ch WHERE ch.cafe_id = cafes.id)) AS with_any_report
               FROM cafes""").fetchone()
        people = c.execute(
            "SELECT count(*) AS accounts FROM users WHERE username IS NOT NULL").fetchone()

    def num(x, digits=1):
        return None if x is None else round(float(x), digits)

    total = cafes["total"] or 0
    return {
        "weekly": weekly,
        "freshness": {
            "cafes_with_reports": fresh["cafes_with_reports"],
            "median_age_hours": num(fresh["median_age_hours"]),
            "share_reported_last_24h": num(fresh["reported_last_24h"] / total, 3) if total else None,
        },
        "search_speed": {r["kind"]: {"searches": r["searches"], "p50_ms": num(r["p50_ms"], 0),
                                     "p95_ms": num(r["p95_ms"], 0)} for r in speed},
        "photos": {**{k: photos[k] for k in ("tagged", "waiting", "failed")},
                   "median_tagging_seconds": num(photos["median_tagging_seconds"])},
        "cafes": dict(cafes),
        "accounts": people["accounts"],
    }


@router.get("/metrics/summary")
def get_summary():
    return summary()
