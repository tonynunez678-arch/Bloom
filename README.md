# Bloom

**Find where you bloom.** A crowdsourced cafe finder that ranks nearby cafes by how well they fit what you want to do right now: deep work, brainstorming, a date, or a slow afternoon.

See [docs/Bloom.md](docs/Bloom.md) for the full design.

## Quick start

Needs [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
git clone https://github.com/tonynunez678-arch/Bloom.git
cd Bloom
docker compose up --build
```

Then open http://localhost:3000. The first start takes a few minutes: it builds the images and downloads the CLIP model (~150 MB).

To see ranked results before anyone has checked in, add FAKE demo check-ins (development only):

```bash
docker compose exec api python -m scripts.demo_checkins
```

To update, pull the latest code and run `docker compose up --build` again. The API applies any new database changes when it starts, so your data is kept. To start over with an empty database instead: `docker compose down -v`, then `docker compose up --build` (this deletes all check-ins and photos).

If no new cafes appear near you, check whether Bloom can reach OpenStreetMap:

```bash
docker compose exec api python -m scripts.check_overpass            # tests each server, shows failed lookups
docker compose exec api python -m scripts.check_overpass --reset    # forget past lookups so the next search retries
```

## Try it on your phone (free)

Phones only share location and the microphone with HTTPS sites. A free [Cloudflare Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) gives your computer's copy of Bloom a temporary public HTTPS address, with no account needed.

In PowerShell, from the Bloom folder:

```powershell
docker compose --profile tunnel up --build
```

Then, in a second PowerShell window:

```powershell
docker compose logs tunnel | Select-String trycloudflare
```

Open the `https://….trycloudflare.com` address it shows on your phone.

- It works only while your computer is on and that command is running, so keep the computer from going to sleep. Press Ctrl+C to stop.
- The address changes every time the tunnel starts.
- Anyone who has the address can use your Bloom, so share it only with people you want testing.
- Quick tunnels don't pass live updates. The app notices, stops trying after 3 attempts, and refreshes the list every minute instead.

**If Cloudflare refuses** (the tunnel log shows `status 429`), use an SSH tunnel instead. Windows includes `ssh`, so there's nothing to install. Start Bloom with `docker compose up`, then in a second window run:

```powershell
ssh -o ServerAliveInterval=30 -R 80:127.0.0.1:3000 nokey@localhost.run
```

It prints an `https://….lhr.life` address; keep the window open while testing. If that one disconnects, [Pinggy](https://pinggy.io) works the same way (its free links are time-limited):

```powershell
ssh -p 443 -o ServerAliveInterval=30 -R0:127.0.0.1:3000 free.pinggy.io
```

Use `127.0.0.1` rather than `localhost`: on Windows, `localhost` can resolve to an IPv6 address that Docker isn't listening on.

## Status

| MVP step | Status |
|---|---|
| 1. Seed cafes | 16 popular San Jose cafes with coordinates in `db/seed/san_jose_cafes.csv` |
| 2. Check-in flow | Done: location check, Wi-Fi speed test, noise reading, outlets and seats, one photo (`web/app/checkin/[id]`) |
| 3. Photo auto-tagging | Done: CLIP (ONNX) tagging worker for lighting and style (`api/app/worker.py`) |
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
for f in ../db/migrations/*.sql; do psql "$DATABASE_URL" -f "$f"; done
psql "$DATABASE_URL" -f ../db/seed/cafes.sql
.venv/bin/python -m scripts.demo_checkins   # optional: FAKE check-ins for development
.venv/bin/uvicorn app.main:app --reload
# in another terminal, to tag photos:
.venv/bin/python -m scripts.download_clip   # once, ~150 MB from huggingface.co
.venv/bin/python -m app.worker
```

Then try `http://localhost:8000/cafes?lat=37.3352&lng=-121.8811&mode=focus&radius_m=3000` (near SJSU), or the interactive docs at `/docs`.

### Frontend

```bash
cd web
npm install
npm run dev        # http://localhost:3000, forwards /api/* to the API on :8000 (override with BLOOM_API_URL)
```

## Opening on your location, and search

The app asks for your location when it opens and shows cafes within 5 km. If location is off or unavailable, it shows downtown San Jose and says why. **Near me** re-centers on you.

The search box does two things:
- **Typing** filters the cafes in the list by name, instantly.
- **Search / Enter** (`GET /search`) finds cafes by name anywhere Bloom knows, nearest first, plus places (cities, neighborhoods, addresses) from [Nominatim](https://nominatim.org), OpenStreetMap's geocoder. Picking a place moves the map there and loads its cafes.

Nominatim's public server allows at most one request per second, asks clients to cache, and forbids search-as-you-type, so place lookups only run on Enter, are cached for 30 days (`place_search_cache`), and wait their turn for a free second across all visitors. Set `NOMINATIM_URL` to use another server.

## Finding cafes anywhere (`api/app/discovery.py`)

Bloom starts with 16 hand-picked San Jose cafes, and finds the rest from [OpenStreetMap](https://www.openstreetmap.org):

1. The map is split into grid squares of about 2 km. When someone searches (up to a 5 km radius), any square that hasn't been checked in the last 30 days is fetched from the Overpass API in one query.
2. New cafes are saved with their OpenStreetMap ID, so they're never added twice. A hand-picked cafe within 80m with a matching name is linked to its OpenStreetMap entry instead of duplicated.
3. Squares are claimed before fetching, so two searches at once don't both query Overpass. Bloom tries three public Overpass servers in turn (`OVERPASS_URL` overrides the list). A busy server often answers "OK" with an error note and no cafes; Bloom treats that as a failure, not as an area with no cafes. If every server fails, the search returns the cafes Bloom already knows, says so, and retries the area 10 minutes later.
4. Cafes nobody has reported on show "No reports yet" instead of a score.
5. **Add a missing cafe** (`POST /cafes`, page `/add`): a user standing in a cafe OpenStreetMap doesn't have can add it at their current location. A cafe with a matching name within 50m is rejected as a duplicate.

Cafe data © OpenStreetMap contributors, under the [Open Database License](https://www.openstreetmap.org/copyright). The app shows this credit under the cafe list.

The public Overpass server is shared and rate-limited, which is fine for development and light use. For a real launch, set `OVERPASS_URL` to a self-hosted Overpass instance, or import a regional extract (for example from Geofabrik) on a schedule.

## Your Garden: accounts, saved cafes and reputation

- **Accounts** (`api/app/auth.py`): username and password. Passwords are hashed with Argon2. Signing in sets a random session token in an HttpOnly, SameSite=Lax cookie, and only its SHA-256 is stored. Set `COOKIE_SECURE=on` when serving over HTTPS. Sign-up and sign-in are rate limited.
- **Check-ins** are tied to the signed-in user by the server; a `user_id` sent by the browser is ignored. Anonymous check-ins still work but count half as much.
- **Your garden** (`/garden`, `api/app/garden.py`): save cafes from their card, and see them with your stats.
- **Reputation** (`api/app/reputation.py`): each signed-in user's reports are compared with other people's at the same cafe around the same time (noise within an hour, Wi-Fi within 3 days, seats within 30 minutes, outlets within 30 days). Each agreeing report adds 0.05 and each far-off one subtracts 0.25, starting at 1.0 and kept between 0.2 and 2.0. A report is only judged when at least two others exist. The worker recomputes everyone every 10 minutes (`python -m app.reputation` does it once). Scoring multiplies each report's weight by its author's reputation.

## Live Bloom: updates as they happen (`api/app/live.py`)

When someone checks in, or a photo is added or finishes tagging, everyone looking at that cafe sees its card update within a moment, marked "Just updated", with no reload.

- Database triggers (`db/migrations/008_live_updates.sql`) send a Postgres `NOTIFY` on the `cafe_updates` channel.
- Each API process keeps one connection listening and passes events to the browsers watching that cafe over Server-Sent Events (`GET /live?cafes=1,2,3`). Because it goes through Postgres, it works with any number of API processes.
- A keep-alive line every 15 seconds stops proxies from closing idle streams, and browsers reconnect on their own if a stream drops. `LIVE_UPDATES=off` turns it off.
- Scores also fade as reports age, so the list quietly refreshes every 5 minutes.

## Growth Rings: metrics (`/growth`, `api/app/metrics.py`)

The design doc's metrics, on a public page that shows totals only (`GET /metrics/summary`):

- **Check-ins and active people per week** for the last 8 weeks (anonymous people counted by device).
- **Freshness:** the median age of each cafe's newest report, and the share of cafes reported on in the last 24 hours.
- **Search speed** over the last 7 days, median and slowest 5%, split into known areas and new areas that had to ask OpenStreetMap. Each search records one timing sample (about 0.3 ms), and samples are kept 30 days. `METRICS=off` turns recording off.
- **Photos:** tagged, waiting and failed, plus the typical wait from upload to tags.
- **Coverage:** cafes by source, how many have any report, and the number of accounts.

Photo-tagging accuracy needs hand-labeled photos, so it's measured separately with `scripts/eval_tagger.py`.

## Rate limits (`api/app/ratelimit.py`)

Counters live in Postgres (`rate_limits` table), so every API process shares them. Each limit is per visitor, in fixed time windows:

| What | Limit |
|---|---|
| Speed test transfers | 30 per 10 min (one full test uses up to 7) |
| Check-ins | 10 per hour |
| Photo uploads | 20 per hour |
| Adding a cafe | 5 per hour |
| Searches | 120 per 10 min |
| OpenStreetMap lookups | 30 per hour per visitor, 300 per hour in total |

Over a limit, the API returns `429 Too Many Requests` with a `Retry-After` header, and the app shows "try again in about N minutes". OpenStreetMap lookups only count when Bloom actually queries OpenStreetMap; over that limit, search keeps working with the cafes it already knows.

**Identifying visitors.** The web server forwards API calls without adding the visitor's address, and passes on any `X-Forwarded-For` header the visitor sends. So by default (`TRUSTED_PROXY_HOPS=0`) the header is ignored, and locally every visitor counts as one. When deployed behind a platform proxy that appends the real address (Fly.io, Railway, Render), set `TRUSTED_PROXY_HOPS=1`. The header is then trusted only for requests from private-network addresses (`TRUSTED_PROXY_CIDRS`), so keep the API itself off the public internet. Set `RATE_LIMITS=off` to disable limits entirely.

## Photos and tagging

1. **Upload** (`POST /cafes/{id}/photos`): a photo must belong to a check-in at the same cafe from the last hour, which also puts it under the 50m rule. Each check-in can have up to 3 photos. The browser shrinks the photo first; the server then re-encodes it as a JPEG of at most 1600px and drops all metadata, including GPS. Files are stored on local disk (`PHOTO_DIR`) behind a small storage class that a cloud bucket can replace.
2. **Queue:** new photos wait in Postgres with no tags. The worker claims them with `FOR UPDATE SKIP LOCKED`, so several workers can run safely. Failed photos are retried up to 3 times, and the error is saved.
3. **Tagging** (`api/app/tagging.py`): CLIP ViT-B/32, run through ONNX Runtime (8-bit quantized, no PyTorch). Each label (natural, dim and bright lighting; minimalist, cozy and industrial style) is described by two sentences, and CLIP picks the closest match within each group. Identical photos reuse earlier tags instead of running the model again.
4. **Scoring:** tags feed the "vibe" attribute for each mode, and cafe cards show the newest photo.

The CI job `clip` downloads the real model and checks that it loads and gives valid, repeatable output; the other tests use a stand-in tagger. Neither measures accuracy. To do that, label some real cafe photos and run `python -m scripts.eval_tagger labels.csv`; it prints accuracy and which labels get mixed up.

## Cafe seed list

`db/seed/san_jose_cafes.csv` is the source of truth. `db/seed/cafes.sql` is generated from it, and a test fails if the two drift apart.

```bash
cd api
python -m scripts.cafes_csv geocode ../db/seed/san_jose_cafes.csv          # fill missing coordinates (needs internet access to nominatim.openstreetmap.org)
python -m scripts.cafes_csv build ../db/seed/san_jose_cafes.csv ../db/seed/cafes.sql
```

All coordinates came from public business listings (the source is noted per cafe), using two agreeing sources where possible. Geocoded ones are marked `nominatim (unverified)`. Check pins on a map before relying on them, since check-ins are only accepted within 50m.

## Tests

```bash
cd api && .venv/bin/pytest -q
```

Frontend helper tests: `cd web && npm test`.

The scoring tests always run. The API tests run only when `DATABASE_URL` is set, and they **wipe the tables**, so use a throwaway database.

## API

| Endpoint | What it does |
|---|---|
| `GET /modes` | The four modes and their weights |
| `GET /cafes?lat&lng&mode&radius_m&limit` | Nearby cafes ranked by match score |
| `GET /cafes/{id}?mode=` | One cafe with a per-attribute breakdown |
| `POST /cafes/{id}/checkins` | Plant a bloom (must be within 50m) |
| `GET /speedtest/download?bytes=` | Random bytes for the check-in speed test (max 25 MB) |
| `POST /speedtest/upload` | Accepts up to 10 MB and reports how much arrived |

## How check-in measurements work (`web/lib/measure.ts`)

- **Wi-Fi:** downloads and uploads random data from Bloom's own API, starting small and growing until one transfer takes at least 1.5 seconds. It measures the connection to Bloom's server, so a far-away server will read lower than a local speed test site.
- **Noise:** listens for 5 seconds with the browser's audio processing turned off and computes the average level. Only the number is kept; no audio is recorded or uploaded, and the microphone is released right away. The conversion to decibels uses a fixed offset (`CALIBRATION_OFFSET_DB`) that varies by phone, so each reading is saved with an anonymous device id for later per-device correction.
- **Location:** the page shows your distance and only enables submitting within 50m; the API enforces the same rule.
