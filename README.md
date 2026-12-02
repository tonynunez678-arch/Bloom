# Bloom

**Find where you bloom.** A crowdsourced cafe finder that ranks nearby cafes by how well they fit what you want to do right now: deep work, brainstorming, a date, or a slow afternoon.

See [docs/Bloom.md](docs/Bloom.md) for the full design.

## Status

| MVP step | Status |
|---|---|
| 1. Seed cafes | Placeholder cafes in `db/seed/cafes.sql`; replace with real ones in your city |
| 2. Check-in flow | API done (`POST /cafes/{id}/checkins`, 50m rule). Browser speed test and mic capture still to do |
| 3. Photo auto-tagging | Schema ready (`photos.tags`); tagging job not built |
| 4. Map + list ranked by mode | API done (`GET /cafes`); frontend not started |
| 5. Live status that fades over time | Time-decayed scoring done |

## How scoring works (`api/app/scoring.py`)

- Each report is weighted by its age (exponential decay; half-lives range from 1 hour for seats to 90 days for decor) and by the reporter's reputation.
- Seat reports are ignored after 2 hours.
- Outliers (more than 3 scaled MADs from the median) are dropped once there are 5 or more readings.
- Each attribute gets a value and a confidence. Low-confidence attributes are pulled toward a neutral 0.5, so cafes without data aren't ranked at the top or bottom.
- Mode presets combine the attributes. A cafe is "in full bloom" when its score is 80 or higher and confidence is reasonable.

## Run it

With Docker:

```bash
docker compose up --build          # Postgres + PostGIS (seeded) and API on :8000
```

Without Docker (needs Postgres 16 + PostGIS):

```bash
cd api
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export DATABASE_URL=postgresql://bloom:bloom@localhost:5432/bloom
psql "$DATABASE_URL" -f ../db/migrations/001_init.sql -f ../db/seed/cafes.sql
.venv/bin/python -m scripts.demo_checkins   # optional: FAKE check-ins for development
.venv/bin/uvicorn app.main:app --reload
```

Then try `http://localhost:8000/cafes?lat=40.7128&lng=-74.006&mode=focus`, or the interactive docs at `/docs`.

## Tests

```bash
cd api && .venv/bin/pytest -q
```

The scoring tests always run. The API tests run only when `DATABASE_URL` is set, and they **wipe the tables**, so use a throwaway database.

## API

| Endpoint | What it does |
|---|---|
| `GET /modes` | The four modes and their weights |
| `GET /cafes?lat&lng&mode&radius_m&limit` | Nearby cafes ranked by match score |
| `GET /cafes/{id}?mode=` | One cafe with a per-attribute breakdown |
| `POST /cafes/{id}/checkins` | Plant a bloom (must be within 50m) |
