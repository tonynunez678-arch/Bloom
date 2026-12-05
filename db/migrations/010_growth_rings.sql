-- Growth Rings: timing samples for the search-speed metric (kept 30 days).
CREATE TABLE IF NOT EXISTS request_timings (
    at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    route       TEXT NOT NULL,            -- e.g. 'search'
    ms          REAL NOT NULL,
    discovery   TEXT                      -- for searches: cached, fetched, failed, ...
);
CREATE INDEX IF NOT EXISTS request_timings_at_idx ON request_timings (route, at);
