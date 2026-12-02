# Bloom

**Tagline:** Find where you bloom.

> In coffee, the bloom is the moment the grounds open up and release their flavor. Bloom helps you find the place where you open up, whether that's ideas for work, a first date, or just a slow afternoon.

## Project Context
- **Status:** Resume project idea, saved for later. Not started.
- **Companion project:** **Mise**, a staff scheduling optimizer for cafes. Mise will be built first.
- **Estimated effort:** About 100–150 hours for the MVP, plus time spent getting users. Bloom has more separate parts and needs real check-ins to be useful.
- **Future integration:** Bloom's busyness data could feed into Mise's staffing forecasts.

## Core Concept
A cafe finder that answers two questions at once: **"Can I work here?"** and **"Will I like being here?"** Users pick a mode, and Bloom ranks nearby cafes by how well each one matches right now. It combines practical work data (Wi-Fi, noise, outlets, seating) with atmosphere matching (lighting, style, music).

## Modes
| Mode | Name | What it finds |
|---|---|---|
| Deep work | **Focus Bloom** | Fast Wi-Fi, quiet, outlets |
| Brainstorming / group work | **Idea Bloom** | Big tables, moderate buzz |
| Dates / meeting friends | **Connection Bloom** | Warm lighting, cozy, conversation-friendly noise |
| Reading / relaxing | **Slow Bloom** | Dim light, soft music, comfy seats |

## Key Features
**Practical data from crowd check-ins**
- Wi-Fi speed test run in the browser, saved with each check-in
- Noise level measured with the Web Audio API, storing only the decibel reading and never the recording
- Outlet and seat availability reported per check-in

**Atmosphere data from photos**
- Uploaded photos auto-tagged for lighting (natural, dim, bright) and style (minimalist, cozy, industrial) by a vision model
- Photo-first feed you can swipe through instead of text reviews

**Matching across both**
- Mode presets turn practical and atmosphere data into one match score (e.g. Focus Bloom = 40% Wi-Fi + 30% quiet + 20% outlets + 10% vibe)
- Live status that fades over time: recent reports count more; seat availability expires after about 2 hours
- Best-time predictions, such as "Usually quiet on Tuesdays 2–4pm," built from past check-ins

## Technical Challenges & Solutions
| Challenge | Solution |
|---|---|
| Crowd reports go stale | Weight each report less as it ages; show a confidence score for each attribute |
| Fake or bad data | Check-ins must be within 50m of the cafe, users earn reputation, outliers are dropped |
| "Near me + matches my mood" search | PostGIS for location search, combined with the weighted match score |
| Phone microphones differ | Normalize decibel readings per device; show quiet / moderate / loud bands instead of raw numbers |
| Photo tagging cost | Tag photos in a background job queue; cache results per photo |
| Real-time updates | WebSockets or Supabase Realtime push status changes to anyone viewing that cafe |

## Suggested Stack
- **Frontend:** Next.js + Mapbox or Leaflet; installable as a phone app (PWA)
- **Backend:** FastAPI or Node, Postgres + PostGIS, Redis for live status
- **ML:** CLIP-style model that tags photos with your own labels without custom training; later fine-tune on photos users have labeled
- **Infra:** Docker, GitHub Actions, Fly.io or Railway

## MVP (about 4–6 weeks)
1. Seed 20–30 cafes in your city
2. Check-in flow: speed test, noise reading, outlets, one photo
3. Auto-tagging of photos
4. Map and list ranked by mode
5. Live status that fades over time

**Stretch goals:** best-time predictions, swipe UI, "notify me when it's quiet," and a dashboard where cafe owners can claim their listing

## Metrics to Track
- Photo-tagging accuracy against a set of photos you've labeled yourself
- Data freshness (median age of reports)
- Active users and weekly check-ins
- Search speed

## Branding
- **Logo:** coffee drop or cup with a flower petal or steam swirl rising from it
- **Colors:** coffee brown `#6F4E37`, cream `#F5EBDD`, soft blossom accent (sage green or blush pink)
- **App wording:** check-ins = "planting a bloom"; favorite spots = "your garden"; a cafe that's a great match right now is "in full bloom"
- **Taglines:** Find where you bloom. / Where ideas and connections bloom. / Brew. Work. Bloom.
- **Distinctive name for repo/domain:** bloom-cafes, bloomspot, getbloom

## Resume Bullet
> Built Bloom, a crowdsourced cafe finder that matches users to spots by work needs (Wi-Fi speed, noise, outlets) and ambiance (CLIP-classified lighting and style), using PostGIS geo-queries and time-decayed confidence scoring.
