-- Accounts, sessions, saved cafes ("your garden") and reputation inputs.
ALTER TABLE users ADD COLUMN IF NOT EXISTS username       TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash  TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS reputation_at  TIMESTAMPTZ;
-- Usernames are unique regardless of letter case.
CREATE UNIQUE INDEX IF NOT EXISTS users_username_uidx ON users (lower(username));

CREATE TABLE IF NOT EXISTS sessions (
    -- SHA-256 of the cookie value; the raw token is never stored.
    token_hash  TEXT PRIMARY KEY,
    user_id     BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user_idx ON sessions (user_id);

CREATE TABLE IF NOT EXISTS garden (
    user_id     BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cafe_id     BIGINT NOT NULL REFERENCES cafes(id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, cafe_id)
);

CREATE INDEX IF NOT EXISTS checkins_user_idx ON checkins (user_id) WHERE user_id IS NOT NULL;
