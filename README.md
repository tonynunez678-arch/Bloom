# Bloom

**Find where you bloom.** A crowdsourced cafe finder that ranks nearby cafes by how well they fit what you want to do right now: deep work, brainstorming, a date, or a slow afternoon.

See [docs/Bloom.md](docs/Bloom.md) for the full design.

## Status

| MVP step | Status |
|---|---|
| 1. Seed cafes | 17 popular San Jose cafes in `db/seed/san_jose_cafes.csv`; 10 have coordinates, 7 need geocoding (see below) |
| 2. Check-in flow | API done (`POST /cafes/{id}/checkins`, 50m rule). Browser speed test and mic capture still to do |
| 3. Photo auto-tagging | Schema ready (`photos.tags`); tagging job not built |
| 4. Map + list ranked by mode | Done: Next.js + Leaflet app in `web/` |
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

Then try `http://localhost:8000/cafes?lat=37.3352&lng=-121.8811&mode=focus&radius_m=3000` (near SJSU), or the interactive docs at `/docs`.

### Frontend

```bash
cd web
npm install
npm run dev        # http://localhost:3000, forwards /api/* to the API on :8000 (override with BLOOM_API_URL)
```

## Cafe seed list

`db/seed/san_jose_cafes.csv` is the source of truth. `db/seed/cafes.sql` is generated from it, and a test fails if the two drift apart.

```bash
cd api
python -m scripts.cafes_csv geocode ../db/seed/san_jose_cafes.csv          # fill missing coordinates (needs internet access to nominatim.openstreetmap.org)
python -m scripts.cafes_csv build ../db/seed/san_jose_cafes.csv ../db/seed/cafes.sql
```

Coordinates for the first 10 cafes came from public business directories (mostly frankiapp.com). Geocoded ones are marked `nominatim (unverified)`. Check pins on a map before relying on them, since check-ins are only accepted within 50m.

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
