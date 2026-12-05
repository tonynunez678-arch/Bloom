"""Background worker that tags uploaded photos (and refreshes reputation
every REPUTATION_EVERY_S).

Postgres is the job queue: the worker claims untagged photos with
FOR UPDATE SKIP LOCKED, so several workers can run without grabbing the same
photo. A photo whose exact bytes were tagged before reuses those tags instead
of running the model again. Failed photos are retried up to MAX_ATTEMPTS
times; a claim older than CLAIM_TIMEOUT is assumed dead and retried.

    python -m app.worker          # run forever
    python -m app.worker --once   # tag what's waiting, then exit
"""
from __future__ import annotations

import io
import json
import logging
import sys
import time

from PIL import Image

from .db import close_pool, conn
from .storage import LocalStorage, storage as default_storage
from .tagging import Tagger

log = logging.getLogger("bloom.worker")

BATCH = 8
MAX_ATTEMPTS = 3
CLAIM_TIMEOUT = "5 minutes"
IDLE_SLEEP_S = 3.0
REPUTATION_EVERY_S = 600


def claim(batch: int = BATCH) -> list[dict]:
    with conn() as c:
        return c.execute(
            f"""UPDATE photos SET claimed_at = now(), tag_attempts = tag_attempts + 1
                WHERE id IN (
                    SELECT id FROM photos
                    WHERE tagged_at IS NULL AND tag_attempts < %s
                      AND (claimed_at IS NULL OR claimed_at < now() - interval '{CLAIM_TIMEOUT}')
                    ORDER BY id
                    FOR UPDATE SKIP LOCKED
                    LIMIT %s)
                RETURNING id, url, sha256""",
            (MAX_ATTEMPTS, batch)).fetchall()


def cached_tags(sha256: str | None) -> tuple[dict, str] | None:
    if not sha256:
        return None
    with conn() as c:
        row = c.execute(
            "SELECT tags, tagger FROM photos WHERE sha256 = %s AND tagged_at IS NOT NULL "
            "AND tags IS NOT NULL LIMIT 1", (sha256,)).fetchone()
    return (row["tags"], row["tagger"]) if row else None


def save_tags(photo_id: int, tags: dict, tagger: str) -> None:
    with conn() as c:
        c.execute("UPDATE photos SET tags = %s, tagger = %s, tagged_at = now(), tag_error = NULL "
                  "WHERE id = %s", (json.dumps(tags), tagger, photo_id))


def save_error(photo_id: int, error: str) -> None:
    with conn() as c:
        c.execute("UPDATE photos SET tag_error = %s, claimed_at = NULL WHERE id = %s",
                  (error[:500], photo_id))


def run_once(tagger: Tagger, store: LocalStorage = default_storage) -> int:
    """Tag one batch. Returns how many photos were handled."""
    jobs = claim()
    for job in jobs:
        try:
            hit = cached_tags(job["sha256"])
            if hit:
                save_tags(job["id"], *hit)
                log.info("photo %s: reused cached tags", job["id"])
                continue
            image = Image.open(io.BytesIO(store.read(job["url"])))
            save_tags(job["id"], tagger.tag(image), tagger.name)
            log.info("photo %s: tagged", job["id"])
        except Exception as e:  # keep going; the photo is retried later
            log.exception("photo %s: tagging failed", job["id"])
            save_error(job["id"], f"{type(e).__name__}: {e}")
    return len(jobs)


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    from .tagging import ClipOnnxTagger

    tagger = ClipOnnxTagger()
    try:
        if "--once" in argv:
            total = 0
            while n := run_once(tagger):
                total += n
            log.info("done: %s photos", total)
            return 0
        from . import reputation
        next_reputation = 0.0
        while True:
            if time.monotonic() >= next_reputation:
                try:
                    reputation.recompute_all()
                    from . import metrics
                    metrics.prune()
                except Exception:
                    log.exception("periodic upkeep failed")
                next_reputation = time.monotonic() + REPUTATION_EVERY_S
            if run_once(tagger) == 0:
                time.sleep(IDLE_SLEEP_S)
    finally:
        close_pool()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
