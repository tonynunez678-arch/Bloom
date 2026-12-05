-- Fixed-window request counters for rate limiting, shared by every API process.
CREATE TABLE IF NOT EXISTS rate_limits (
    key           TEXT NOT NULL,         -- e.g. 'checkin:203.0.113.7'
    window_start  BIGINT NOT NULL,       -- unix seconds, a multiple of the window length
    count         INTEGER NOT NULL,
    PRIMARY KEY (key, window_start)
);
