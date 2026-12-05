"""Live Bloom: push cafe updates to open pages as they happen.

Database triggers (db/migrations/008_live_updates.sql) send a Postgres
NOTIFY on the `cafe_updates` channel whenever someone checks in or a photo
is added or tagged. Each API process keeps one connection LISTENing, and
hands each notification to the browsers watching that cafe over
Server-Sent Events (GET /live?cafes=1,2,3). Because the fan-out goes through
Postgres, it works with any number of API processes.

The browser's EventSource reconnects by itself if the stream drops. A
comment line is sent every HEARTBEAT_S so proxies don't close an idle stream.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass, field

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from . import ratelimit
from .db import DATABASE_URL
from .ratelimit import Limit

log = logging.getLogger("bloom.live")
router = APIRouter(tags=["live"])

CHANNEL = "cafe_updates"
HEARTBEAT_S = 15
MAX_CAFES = 200
QUEUE_SIZE = 100
LIVE_CONNECT = Limit("live", 60, 600)


@dataclass(eq=False)
class Subscriber:
    cafe_ids: set[int]
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(QUEUE_SIZE))


class Hub:
    """Hands each event to the subscribers watching its cafe (in this process)."""

    def __init__(self) -> None:
        self.subscribers: set[Subscriber] = set()

    def subscribe(self, cafe_ids: set[int]) -> Subscriber:
        sub = Subscriber(cafe_ids)
        self.subscribers.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self.subscribers.discard(sub)

    def publish(self, event: dict) -> int:
        delivered = 0
        for sub in list(self.subscribers):
            if event.get("cafe_id") in sub.cafe_ids:
                try:
                    sub.queue.put_nowait(event)
                    delivered += 1
                except asyncio.QueueFull:
                    pass  # a stuck browser; it will refresh on reconnect
        return delivered


hub = Hub()


async def listen_forever(stop: asyncio.Event) -> None:
    """LISTEN for cafe updates and publish them, reconnecting on errors."""
    import psycopg

    delay = 1.0
    while not stop.is_set():
        try:
            async with await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True) as aconn:
                await aconn.execute(f"LISTEN {CHANNEL}")
                log.info("listening for live updates")
                delay = 1.0
                while not stop.is_set():
                    # Returns after 5s without notifications, so `stop` is checked regularly.
                    async for note in aconn.notifies(timeout=5):
                        try:
                            hub.publish(json.loads(note.payload))
                        except ValueError:
                            log.warning("bad live payload: %r", note.payload)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("live listener failed; retrying in %.0fs", delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)


def parse_ids(cafes: str) -> set[int]:
    try:
        ids = {int(x) for x in cafes.split(",") if x.strip()}
    except ValueError:
        raise HTTPException(422, "cafes must be a comma-separated list of ids") from None
    if not ids or len(ids) > MAX_CAFES:
        raise HTTPException(422, f"Watch between 1 and {MAX_CAFES} cafes")
    return ids


def sse(event: str, data: dict | None = None) -> str:
    return f"event: {event}\ndata: {json.dumps(data or {})}\n\n"


@router.get("/live", dependencies=[Depends(ratelimit.limiter(LIVE_CONNECT))])
async def live(request: Request, cafes: str = Query(..., max_length=2000)):
    """Server-Sent Events: an `update` event whenever a watched cafe changes."""
    ids = parse_ids(cafes)
    sub = hub.subscribe(ids)

    async def stream():
        try:
            yield "retry: 3000\n\n"  # reconnect after 3s if the stream drops
            yield sse("ready", {"watching": len(ids)})
            while True:
                try:
                    event = await asyncio.wait_for(sub.queue.get(), timeout=HEARTBEAT_S)
                    yield sse("update", event)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield ": keep-alive\n\n"
        finally:
            hub.unsubscribe(sub)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform",
        "X-Accel-Buffering": "no",  # tell nginx-style proxies not to buffer
    })


def enabled() -> bool:
    return os.environ.get("LIVE_UPDATES", "on").lower() not in ("0", "off", "false")
