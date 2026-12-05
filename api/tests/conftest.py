from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def apply_migrations(c) -> None:
    for f in sorted((ROOT / "db/migrations").glob("*.sql")):
        c.execute(f.read_text())
