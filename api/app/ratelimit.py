"""Rate limiting, stored in Postgres so every API process shares the counts.

Each limit is a fixed window: at most `limit` requests per `window_s` seconds
per visitor. A window can allow up to twice the limit across its boundary,
which is fine for stopping abuse. (Redis could replace this table later.)

Who is the visitor? The API sits behind the Next.js server, which forwards
requests without adding the caller's address, and passes on any
X-Forwarded-For the caller made up. So the header is only trusted when:
  1. the request comes straight from a trusted proxy address
     (TRUSTED_PROXY_CIDRS, private networks by default), and
  2. TRUSTED_PROXY_HOPS is set to the number of proxies in front of the app
     that append the real address (1 on Fly.io or Railway).
The entry that many places from the right is the visitor; anything further
left could be made up. With the default of 0, the header is ignored.
"""
from __future__ import annotations

import ipaddress
import logging
import os
import random
import time
from dataclasses import dataclass

from fastapi import HTTPException, Request

from .db import conn

log = logging.getLogger("bloom.ratelimit")

ENABLED = os.environ.get("RATE_LIMITS", "on").lower() not in ("0", "off", "false")
TRUSTED_PROXY_HOPS = int(os.environ.get("TRUSTED_PROXY_HOPS", "0"))
TRUSTED_PROXY_CIDRS = [
    ipaddress.ip_network(c.strip()) for c in os.environ.get(
        "TRUSTED_PROXY_CIDRS", "127.0.0.0/8,::1/128,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7"
    ).split(",") if c.strip()
]


@dataclass(frozen=True)
class Limit:
    name: str
    limit: int
    window_s: int


SPEEDTEST = Limit("speedtest", 30, 600)        # one full test uses up to 7 transfers
CHECKIN = Limit("checkin", 10, 3600)
PHOTO = Limit("photo", 20, 3600)
ADD_CAFE = Limit("add_cafe", 5, 3600)
SEARCH = Limit("search", 120, 600)
TEXT_SEARCH = Limit("text_search", 30, 600)   # the search box (may query Nominatim)
# OpenStreetMap lookups. Going over these skips discovery; search still works.
DISCOVERY_PER_VISITOR = Limit("discovery", 30, 3600)
DISCOVERY_GLOBAL = Limit("discovery_all", 300, 3600)


def _trusted(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    return any(ip in net for net in TRUSTED_PROXY_CIDRS)


def client_ip(request: Request, hops: int | None = None) -> str:
    hops = TRUSTED_PROXY_HOPS if hops is None else hops
    peer = request.client.host if request.client else "unknown"
    if hops <= 0 or not _trusted(peer):
        return peer
    chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if len(chain) < hops:
        return peer
    candidate = chain[-hops]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return peer


def hit(key: str, limit: Limit, now: float | None = None) -> tuple[bool, int]:
    """Count one request. Returns (allowed, seconds until the window resets)."""
    now = time.time() if now is None else now
    start = int(now // limit.window_s) * limit.window_s
    with conn() as c:
        count = c.execute(
            """INSERT INTO rate_limits (key, window_start, count) VALUES (%s, %s, 1)
               ON CONFLICT (key, window_start) DO UPDATE SET count = rate_limits.count + 1
               RETURNING count""",
            (f"{limit.name}:{key}", start)).fetchone()["count"]
        if random.random() < 0.01:  # tidy up now and then
            c.execute("DELETE FROM rate_limits WHERE window_start < %s", (int(now) - 2 * 86400,))
    return count <= limit.limit, max(1, start + limit.window_s - int(now))


def check(request: Request, limit: Limit) -> None:
    """Raise 429 when this visitor is over the limit."""
    if not ENABLED:
        return
    ip = client_ip(request)
    allowed, retry_after = hit(ip, limit)
    if not allowed:
        log.warning("rate limited: %s for %s", limit.name, ip)
        minutes = max(1, round(retry_after / 60))
        raise HTTPException(
            429, f"Too many requests. Please try again in about {minutes} minute{'s' if minutes != 1 else ''}.",
            headers={"Retry-After": str(retry_after)})


def allow_discovery(request: Request) -> bool:
    """Whether this search may query OpenStreetMap. Called only when a fetch
    is actually needed, so cached searches don't count. Never raises."""
    if not ENABLED:
        return True
    try:
        per_visitor, _ = hit(client_ip(request), DISCOVERY_PER_VISITOR)
        if not per_visitor:
            return False
        overall, _ = hit("all", DISCOVERY_GLOBAL)
        return overall
    except Exception:
        log.exception("discovery rate check failed")
        return False


def limiter(limit: Limit):
    """FastAPI dependency: `dependencies=[Depends(limiter(CHECKIN))]`."""
    def dep(request: Request) -> None:
        check(request, limit)
    return dep
