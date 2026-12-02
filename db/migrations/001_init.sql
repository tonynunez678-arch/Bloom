-- Bloom initial schema
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS cafes (
    id          BIGSERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    address     TEXT,
    location    GEOGRAPHY(POINT, 4326) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS cafes_location_gix ON cafes USING GIST (location);

CREATE TABLE IF NOT EXISTS users (
    id            BIGSERIAL PRIMARY KEY,
    display_name  TEXT NOT NULL,
    -- Multiplier applied to this user's reports. New users start at 1.0.
    reputation    DOUBLE PRECISION NOT NULL DEFAULT 1.0 CHECK (reputation >= 0),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

DO $$ BEGIN
    CREATE TYPE availability AS ENUM ('none', 'few', 'plenty');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- A check-in ("planting a bloom"). Every measurement is optional so a user
-- can report just what they have.
CREATE TABLE IF NOT EXISTS checkins (
    id              BIGSERIAL PRIMARY KEY,
    cafe_id         BIGINT NOT NULL REFERENCES cafes(id) ON DELETE CASCADE,
    user_id         BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Where the user was when checking in (used for the 50m rule).
    location        GEOGRAPHY(POINT, 4326) NOT NULL,
    wifi_down_mbps  DOUBLE PRECISION CHECK (wifi_down_mbps >= 0),
    wifi_up_mbps    DOUBLE PRECISION CHECK (wifi_up_mbps >= 0),
    -- Only the decibel reading is stored, never audio.
    noise_db        DOUBLE PRECISION CHECK (noise_db BETWEEN 0 AND 140),
    device_id       TEXT,
    outlets         availability,
    seats           availability
);
CREATE INDEX IF NOT EXISTS checkins_cafe_time_idx ON checkins (cafe_id, created_at DESC);

CREATE TABLE IF NOT EXISTS photos (
    id          BIGSERIAL PRIMARY KEY,
    cafe_id     BIGINT NOT NULL REFERENCES cafes(id) ON DELETE CASCADE,
    checkin_id  BIGINT REFERENCES checkins(id) ON DELETE SET NULL,
    url         TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Filled in by the background tagging job, e.g. {"dim": 0.8, "cozy": 0.7}
    tags        JSONB,
    tagged_at   TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS photos_cafe_idx ON photos (cafe_id, created_at DESC);
