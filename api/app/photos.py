"""Photo upload and serving."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from . import images, ratelimit
from .db import conn
from .storage import storage

router = APIRouter(tags=["photos"])

MAX_PHOTOS_PER_CHECKIN = 3
CHECKIN_PHOTO_WINDOW = "1 hour"


def photo_url(key: str) -> str:
    return f"/photos/{key}"


@router.post("/cafes/{cafe_id}/photos", status_code=201,
             dependencies=[Depends(ratelimit.limiter(ratelimit.PHOTO))])
async def upload_photo(cafe_id: int, checkin_id: int = Form(...), file: UploadFile = File(...)):
    """Attach a photo to a recent check-in at this cafe.

    Tying photos to a check-in means the 50m rule covers them too. The photo
    is cleaned (re-encoded, metadata removed) and queued for tagging.
    """
    raw = await file.read(images.MAX_UPLOAD_BYTES + 1)
    try:
        img = images.clean(raw)
    except images.InvalidImage as e:
        raise HTTPException(422, str(e)) from e

    with conn() as c:
        checkin = c.execute(
            f"""SELECT ch.id,
                       (SELECT count(*) FROM photos p WHERE p.checkin_id = ch.id) AS photo_count
                FROM checkins ch
                WHERE ch.id = %s AND ch.cafe_id = %s
                  AND ch.created_at > now() - interval '{CHECKIN_PHOTO_WINDOW}'""",
            (checkin_id, cafe_id)).fetchone()
        if checkin is None:
            raise HTTPException(403, "Photos must be added within an hour of checking in at this cafe.")
        if checkin["photo_count"] >= MAX_PHOTOS_PER_CHECKIN:
            raise HTTPException(409, f"A check-in can have at most {MAX_PHOTOS_PER_CHECKIN} photos.")
        key = storage.save(img.data)
        row = c.execute(
            """INSERT INTO photos (cafe_id, checkin_id, url, sha256, width, height)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, created_at""",
            (cafe_id, checkin_id, key, img.sha256, img.width, img.height)).fetchone()
    return {**row, "url": photo_url(key), "width": img.width, "height": img.height, "tags": None}


@router.get("/cafes/{cafe_id}/photos")
def list_photos(cafe_id: int, limit: int = 30):
    with conn() as c:
        rows = c.execute(
            """SELECT id, url, width, height, created_at, tags, tagged_at
               FROM photos WHERE cafe_id = %s ORDER BY created_at DESC LIMIT %s""",
            (cafe_id, min(limit, 100))).fetchall()
    return [{**r, "url": photo_url(r["url"])} for r in rows]


@router.get("/photos/{key}")
def get_photo(key: str):
    try:
        path = storage.path(key)
    except FileNotFoundError:
        raise HTTPException(404, "Photo not found") from None
    if not path.exists():
        raise HTTPException(404, "Photo not found")
    # Keys are random and files never change, so browsers can cache forever.
    return FileResponse(path, media_type="image/jpeg",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})
