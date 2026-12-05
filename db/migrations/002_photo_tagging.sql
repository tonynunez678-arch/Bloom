-- Photo storage details and the tagging queue.
ALTER TABLE photos ADD COLUMN IF NOT EXISTS sha256       TEXT;
ALTER TABLE photos ADD COLUMN IF NOT EXISTS width        INTEGER;
ALTER TABLE photos ADD COLUMN IF NOT EXISTS height       INTEGER;
-- Queue bookkeeping for the tagging worker.
ALTER TABLE photos ADD COLUMN IF NOT EXISTS tag_attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE photos ADD COLUMN IF NOT EXISTS claimed_at   TIMESTAMPTZ;
ALTER TABLE photos ADD COLUMN IF NOT EXISTS tag_error    TEXT;
ALTER TABLE photos ADD COLUMN IF NOT EXISTS tagger       TEXT;

-- Untagged photos, oldest first: what the worker scans.
CREATE INDEX IF NOT EXISTS photos_untagged_idx ON photos (id) WHERE tagged_at IS NULL;
-- Reuse tags for identical images instead of running the model again.
CREATE INDEX IF NOT EXISTS photos_sha256_idx ON photos (sha256) WHERE tagged_at IS NOT NULL;
