-- Minimum spacing between calls to an outside service, shared by all API
-- processes (e.g. Nominatim allows one request per second).
CREATE TABLE IF NOT EXISTS throttles (
    name     TEXT PRIMARY KEY,
    last_at  TIMESTAMPTZ NOT NULL
);
