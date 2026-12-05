-- Cafes discovered from OpenStreetMap, and cafes added by users.
ALTER TABLE cafes ADD COLUMN IF NOT EXISTS source   TEXT NOT NULL DEFAULT 'seed'
    CHECK (source IN ('seed', 'osm', 'user'));
-- OpenStreetMap element, e.g. ('node', 123456). Unique so a cafe is never added twice.
ALTER TABLE cafes ADD COLUMN IF NOT EXISTS osm_type TEXT CHECK (osm_type IN ('node', 'way', 'relation'));
ALTER TABLE cafes ADD COLUMN IF NOT EXISTS osm_id   BIGINT;
ALTER TABLE cafes ADD COLUMN IF NOT EXISTS osm_seen_at TIMESTAMPTZ;
CREATE UNIQUE INDEX IF NOT EXISTS cafes_osm_uidx ON cafes (osm_type, osm_id) WHERE osm_id IS NOT NULL;

-- Which grid cells have been fetched from OpenStreetMap, and when.
-- A cell is a 0.02 x 0.02 degree square (about 2.2 x 1.8 km in San Jose),
-- identified by its south-west corner in units of 0.02 degrees.
CREATE TABLE IF NOT EXISTS discovered_cells (
    cell_lat    INTEGER NOT NULL,
    cell_lng    INTEGER NOT NULL,
    fetched_at  TIMESTAMPTZ NOT NULL,
    cafe_count  INTEGER,
    PRIMARY KEY (cell_lat, cell_lng)
);
