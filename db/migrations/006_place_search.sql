-- Saved place-search results from Nominatim (OpenStreetMap's geocoder), so
-- repeated searches don't hit its public server again.
CREATE TABLE IF NOT EXISTS place_search_cache (
    query       TEXT PRIMARY KEY,   -- normalized search text
    results     JSONB NOT NULL,
    fetched_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
