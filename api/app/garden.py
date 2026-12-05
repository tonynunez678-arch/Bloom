"""Your garden: the cafes a user has saved."""
from fastapi import APIRouter, Depends, HTTPException

from .auth import require_user
from .db import conn

router = APIRouter(prefix="/me/garden", tags=["garden"])


@router.get("")
def list_garden(user: dict = Depends(require_user)):
    with conn() as c:
        return c.execute(
            """SELECT cf.id, cf.name, cf.address, ST_Y(cf.location::geometry) AS lat,
                      ST_X(cf.location::geometry) AS lng, g.created_at AS saved_at
               FROM garden g JOIN cafes cf ON cf.id = g.cafe_id
               WHERE g.user_id = %s ORDER BY g.created_at DESC""", (user["id"],)).fetchall()


@router.get("/ids")
def garden_ids(user: dict = Depends(require_user)):
    """Just the cafe ids, for marking saved cafes in a list."""
    with conn() as c:
        return [r["cafe_id"] for r in c.execute("SELECT cafe_id FROM garden WHERE user_id = %s",
                                                (user["id"],)).fetchall()]


@router.put("/{cafe_id}", status_code=204)
def save(cafe_id: int, user: dict = Depends(require_user)):
    with conn() as c:
        if not c.execute("SELECT 1 FROM cafes WHERE id = %s", (cafe_id,)).fetchone():
            raise HTTPException(404, "Cafe not found")
        c.execute("INSERT INTO garden (user_id, cafe_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                  (user["id"], cafe_id))


@router.delete("/{cafe_id}", status_code=204)
def remove(cafe_id: int, user: dict = Depends(require_user)):
    with conn() as c:
        c.execute("DELETE FROM garden WHERE user_id = %s AND cafe_id = %s", (user["id"], cafe_id))
