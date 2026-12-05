import os

import pytest

from app import migrate

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


def test_migrations_can_run_twice_on_an_existing_database():
    first = migrate.apply_all()
    second = migrate.apply_all()
    assert first == second and first[0] == "001_init.sql" and "005_discovery_errors.sql" in first
    from app.db import conn
    with conn() as c:
        cols = {r["column_name"] for r in c.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'discovered_cells'").fetchall()}
    assert "last_error" in cols


def test_missing_directory_is_skipped(tmp_path):
    assert migrate.apply_all(tmp_path / "nope") == []
