import asyncio
import json
import os

import pytest

from app.live import Hub, parse_ids, sse


def test_hub_delivers_only_to_watchers():
    async def run():
        hub = Hub()
        a, b = hub.subscribe({1, 2}), hub.subscribe({3})
        assert hub.publish({"cafe_id": 2, "reason": "checkin"}) == 1
        assert a.queue.get_nowait() == {"cafe_id": 2, "reason": "checkin"}
        assert b.queue.empty()
        hub.unsubscribe(a)
        assert hub.publish({"cafe_id": 2}) == 0
    asyncio.run(run())


def test_full_queue_drops_instead_of_blocking():
    async def run():
        hub = Hub()
        sub = hub.subscribe({1})
        for _ in range(sub.queue.maxsize + 5):
            hub.publish({"cafe_id": 1})
        assert sub.queue.full()
    asyncio.run(run())


def test_parse_ids_and_sse_format():
    assert parse_ids("1, 2,3") == {1, 2, 3}
    for bad in ("", "a,b", ",".join(str(i) for i in range(300))):
        with pytest.raises(Exception):
            parse_ids(bad)
    assert sse("update", {"cafe_id": 1}) == 'event: update\ndata: {"cafe_id": 1}\n\n'


needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@needs_db
def test_triggers_notify_on_checkin_photo_and_tagging():
    import psycopg
    from app.db import DATABASE_URL, conn
    from conftest import apply_migrations
    with conn() as c:
        apply_migrations(c)
        c.execute("TRUNCATE photos, checkins, cafes, users RESTART IDENTITY CASCADE")
        c.execute("INSERT INTO cafes (name, location) VALUES ('Philz', ST_MakePoint(-121.885, 37.3336)::geography)")
    with psycopg.connect(DATABASE_URL, autocommit=True) as listener:
        listener.execute("LISTEN cafe_updates")
        # Separate transactions, as in the app (Postgres merges identical
        # notifications sent within one transaction).
        for sql in ["INSERT INTO checkins (cafe_id, location, noise_db) VALUES (1, ST_MakePoint(-121.885, 37.3336)::geography, 50)",
                    "INSERT INTO photos (cafe_id, url) VALUES (1, 'x.jpg')",
                    "UPDATE photos SET tagged_at = now(), tags = '{}'",
                    "UPDATE photos SET tag_attempts = 2"]:  # unrelated change: no event
            with conn() as c:
                c.execute(sql)
        got = [json.loads(n.payload) for n in listener.notifies(timeout=1)]
    assert got == [{"cafe_id": 1, "reason": "checkin"}, {"cafe_id": 1, "reason": "photo"},
                   {"cafe_id": 1, "reason": "photo"}]


@needs_db
def test_live_endpoint_streams_an_update_end_to_end():
    """Real server process: open the stream, check in, and the update arrives."""
    import socket
    import subprocess
    import sys
    import time

    import httpx
    from app.db import conn

    with conn() as c:
        c.execute("TRUNCATE photos, checkins, cafes, users, rate_limits RESTART IDENTITY CASCADE")
        c.execute("INSERT INTO cafes (name, location) VALUES ('Philz', ST_MakePoint(-121.885, 37.3336)::geography)")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
                              env={**os.environ, "RATE_LIMITS": "off"},
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(50):
            try:
                if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        time.sleep(0.5)  # let the listener connect
        events = []
        with httpx.Client(timeout=10) as client, client.stream("GET", f"{base}/live", params={"cafes": "1"}) as r:
            assert r.headers["content-type"].startswith("text/event-stream")
            lines = r.iter_lines()
            for line in lines:
                if line.startswith("event: ready"):
                    break
            assert httpx.post(f"{base}/cafes/1/checkins", json={"lat": 37.3336, "lng": -121.885, "seats": "few"}).status_code == 201
            for line in lines:
                if line.startswith("data:") and "checkin" in line:
                    events.append(json.loads(line[5:]))
                    break
        assert events == [{"cafe_id": 1, "reason": "checkin"}]
    finally:
        server.terminate()
        server.wait(timeout=10)
