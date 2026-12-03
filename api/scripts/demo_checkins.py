"""Insert FAKE check-ins and photo tags so the ranking has something to show.

Development only. Every row it writes is synthetic, so never run it against a
database with real users. Each cafe gets a made-up archetype so the modes rank them differently.

    python -m scripts.demo_checkins
"""
import json
import random
from datetime import datetime, timedelta, timezone

from app.db import close_pool, conn

# Archetypes handed out round-robin by cafe id, so the modes rank cafes
# differently. These say nothing about the real cafes.
# (wifi Mbps, noise dB, outlets, seats, photo tags)
ARCHETYPES = [
    (120, 42, "plenty", "few",    {"minimalist": 0.9, "bright": 0.6}),  # focus
    (60, 66, "few",    "plenty", {"industrial": 0.9, "natural": 0.6}),  # idea
    (20, 57, "none",   "few",    {"dim": 0.8, "cozy": 0.9}),            # connection
    (15, 50, "few",    "few",    {"dim": 0.95, "cozy": 0.8}),           # slow
    (35, 72, "none",   "none",   {"natural": 0.8, "cozy": 0.6}),        # busy
]


def main(seed: int = 7):
    rng = random.Random(seed)
    now = datetime.now(timezone.utc)
    with conn() as c:
        cafes = c.execute("SELECT id, ST_X(location::geometry) AS lng, "
                          "ST_Y(location::geometry) AS lat FROM cafes").fetchall()
        n = 0
        for cafe in cafes:
            wifi, db, outlets, seats, tags = ARCHETYPES[cafe["id"] % len(ARCHETYPES)]
            for _ in range(rng.randint(4, 9)):
                c.execute(
                    """INSERT INTO checkins (cafe_id, created_at, location, wifi_down_mbps,
                                             noise_db, outlets, seats)
                       VALUES (%s, %s, ST_MakePoint(%s, %s)::geography, %s, %s, %s, %s)""",
                    (cafe["id"], now - timedelta(minutes=rng.randint(5, 600)),
                     cafe["lng"], cafe["lat"], max(1, rng.gauss(wifi, wifi * 0.15)),
                     rng.gauss(db, 3), outlets, seats))
                n += 1
            c.execute("INSERT INTO photos (cafe_id, url, tags, tagged_at) VALUES (%s, %s, %s, now())",
                      (cafe["id"], f"https://example.invalid/{cafe['id']}.jpg", json.dumps(tags)))
    print(f"Inserted {n} fake check-ins across {len(cafes)} cafes.")


if __name__ == "__main__":
    try:
        main()
    finally:
        close_pool()
