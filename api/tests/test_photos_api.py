"""Photo upload -> tagging queue -> scoring, against a real database.

Uses a stand-in tagger so it runs without the CLIP model. Skipped unless
DATABASE_URL is set; wipes the tables.
"""
import io
import os

import pytest
from PIL import Image

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL not set", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from app import worker  # noqa: E402
from app.db import conn  # noqa: E402
from app.main import app  # noqa: E402
from app.storage import storage  # noqa: E402
from conftest import apply_migrations  # noqa: E402

client = TestClient(app)
CAFE = (37.3336, -121.8851)


class FakeTagger:
    name = "fake"

    def __init__(self, tags=None, fail=False):
        self.calls = 0
        self.tags = tags or {"dim": 0.9, "natural": 0.05, "bright": 0.05,
                             "cozy": 0.8, "minimalist": 0.1, "industrial": 0.1}
        self.fail = fail

    def tag(self, image):
        self.calls += 1
        if self.fail:
            raise RuntimeError("model exploded")
        return self.tags


def jpeg(color=(120, 80, 40)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (640, 480), color).save(buf, format="JPEG")
    return buf.getvalue()


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "root", tmp_path)
    with conn() as c:
        apply_migrations(c)
        c.execute("TRUNCATE photos, checkins, cafes, users, discovered_cells, rate_limits, place_search_cache, request_timings RESTART IDENTITY CASCADE")
        c.execute("INSERT INTO cafes (name, location) VALUES ('Philz', ST_MakePoint(%s, %s)::geography), "
                  "('Other', ST_MakePoint(%s, %s)::geography)",
                  (CAFE[1], CAFE[0], CAFE[1] + 0.01, CAFE[0]))
    yield


def checkin(cafe_id=1) -> int:
    lat, lng = CAFE if cafe_id == 1 else (CAFE[0], CAFE[1] + 0.01)
    r = client.post(f"/cafes/{cafe_id}/checkins", json={"lat": lat, "lng": lng, "seats": "few"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def upload(checkin_id, data=None, cafe_id=1):
    return client.post(f"/cafes/{cafe_id}/photos", data={"checkin_id": str(checkin_id)},
                       files={"file": ("p.jpg", data or jpeg(), "image/jpeg")})


def test_upload_tag_and_score_flow():
    r = upload(checkin())
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["url"].startswith("/photos/") and body["tags"] is None

    # Served back as a JPEG with long-lived caching.
    img = client.get(body["url"])
    assert img.headers["content-type"] == "image/jpeg"
    assert "immutable" in img.headers["cache-control"]

    tagger = FakeTagger()
    assert worker.run_once(tagger) == 1
    assert worker.run_once(tagger) == 0  # nothing left
    photos = client.get("/cafes/1/photos").json()
    assert photos[0]["tags"]["cozy"] == 0.8

    # Search shows the photo, and the dim/cozy tags lift the vibe for Slow Bloom.
    res = client.get("/cafes", params={"lat": CAFE[0], "lng": CAFE[1], "mode": "slow"}).json()["results"]
    philz = next(c for c in res if c["name"] == "Philz")
    other = next(c for c in res if c["name"] == "Other")
    assert philz["photo_url"] == body["url"]
    assert other["photo_url"] is None
    assert philz["attributes"]["vibe"]["value"] == pytest.approx(0.9)


def test_identical_photo_reuses_cached_tags():
    cid = checkin()
    upload(cid, jpeg((10, 20, 30)))
    tagger = FakeTagger()
    worker.run_once(tagger)
    upload(cid, jpeg((10, 20, 30)))
    worker.run_once(tagger)
    assert tagger.calls == 1
    tags = [p["tags"] for p in client.get("/cafes/1/photos").json()]
    assert tags[0] == tags[1]


def test_failures_are_recorded_and_retried_then_given_up():
    upload(checkin())
    for _ in range(worker.MAX_ATTEMPTS):
        assert worker.run_once(FakeTagger(fail=True)) == 1
    assert worker.run_once(FakeTagger()) == 0  # out of attempts
    with conn() as c:
        row = c.execute("SELECT tag_error, tag_attempts, tagged_at FROM photos").fetchone()
    assert "model exploded" in row["tag_error"]
    assert row["tag_attempts"] == worker.MAX_ATTEMPTS and row["tagged_at"] is None


def test_needs_a_recent_checkin_at_the_same_cafe():
    assert upload(999).status_code == 403
    assert upload(checkin(cafe_id=2), cafe_id=1).status_code == 403
    cid = checkin()
    with conn() as c:
        c.execute("UPDATE checkins SET created_at = now() - interval '2 hours' WHERE id = %s", (cid,))
    assert upload(cid).status_code == 403


def test_photo_limit_per_checkin():
    cid = checkin()
    for i in range(3):
        assert upload(cid, jpeg((i, i, i))).status_code == 201
    assert upload(cid).status_code == 409


def test_rejects_non_images_and_bad_keys():
    r = client.post("/cafes/1/photos", data={"checkin_id": str(checkin())},
                    files={"file": ("x.jpg", b"definitely not a jpeg", "image/jpeg")})
    assert r.status_code == 422
    assert client.get("/photos/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/photos/" + "0" * 32 + ".jpg").status_code == 404
