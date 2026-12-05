"""Apply database migrations when the API starts.

Every file in db/migrations is written to be safe to run again (IF NOT
EXISTS and similar), so they all run in order on each start. That keeps an
existing database up to date without deleting it. An advisory lock stops
several API processes from migrating at once.
"""
import logging
import os
from pathlib import Path

from .db import conn

log = logging.getLogger("bloom.migrate")

MIGRATIONS_DIR = Path(os.environ.get("MIGRATIONS_DIR", Path(__file__).resolve().parents[2] / "db" / "migrations"))
LOCK_ID = 7_265_001  # any constant shared by all Bloom processes


def apply_all(directory: Path = MIGRATIONS_DIR) -> list[str]:
    files = sorted(directory.glob("*.sql")) if directory.is_dir() else []
    if not files:
        log.warning("No migrations found in %s; skipping", directory)
        return []
    with conn() as c:
        c.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
        try:
            for f in files:
                c.execute(f.read_text())
        finally:
            c.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))
    log.info("Applied %s migrations from %s", len(files), directory)
    return [f.name for f in files]
