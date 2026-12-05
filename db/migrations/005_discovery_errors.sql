-- Why the last OpenStreetMap lookup for a cell failed (NULL after a success).
ALTER TABLE discovered_cells ADD COLUMN IF NOT EXISTS last_error TEXT;
