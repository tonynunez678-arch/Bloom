-- Live Bloom: tell listening API processes when a cafe's data changes.
-- Payload: {"cafe_id": 12, "reason": "checkin" | "photo"}
CREATE OR REPLACE FUNCTION bloom_notify_cafe() RETURNS trigger AS $$
BEGIN
    PERFORM pg_notify('cafe_updates',
                      json_build_object('cafe_id', NEW.cafe_id, 'reason', TG_ARGV[0])::text);
    RETURN NEW;
END
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS checkins_notify ON checkins;
CREATE TRIGGER checkins_notify AFTER INSERT ON checkins
    FOR EACH ROW EXECUTE FUNCTION bloom_notify_cafe('checkin');

-- A new photo changes the card's picture; finished tagging changes the vibe score.
DROP TRIGGER IF EXISTS photos_added_notify ON photos;
CREATE TRIGGER photos_added_notify AFTER INSERT ON photos
    FOR EACH ROW EXECUTE FUNCTION bloom_notify_cafe('photo');
DROP TRIGGER IF EXISTS photos_tagged_notify ON photos;
CREATE TRIGGER photos_tagged_notify AFTER UPDATE OF tagged_at ON photos
    FOR EACH ROW WHEN (NEW.tagged_at IS NOT NULL AND OLD.tagged_at IS DISTINCT FROM NEW.tagged_at)
    EXECUTE FUNCTION bloom_notify_cafe('photo');
