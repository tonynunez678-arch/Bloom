import os

import pytest

from app import reputation
from app.reputation import judge, score

# --- Reputation rules (no database) -----------------------------------------


@pytest.mark.parametrize("field,mine,others,verdict", [
    ("noise_db", 52, [50, 55], "agree"),
    ("noise_db", 75, [50, 52], "outlier"),
    ("noise_db", 63, [50, 52], "unsure"),
    ("noise_db", 50, [51], None),                     # too few to judge
    ("wifi_down_mbps", 40, [50, 60], "agree"),
    ("wifi_down_mbps", 500, [50, 60], "outlier"),
    ("wifi_down_mbps", 2, [50, 60], "outlier"),
    ("seats", "few", ["plenty", "plenty"], "agree"),
    ("seats", "none", ["plenty", "plenty"], "outlier"),
    ("outlets", "plenty", ["plenty", "few"], "agree"),
])
def test_judge(field, mine, others, verdict):
    assert judge(field, mine, others) == verdict


def test_score_is_bounded():
    assert score([]) == 1.0
    assert score(["agree"] * 4) == 1.2
    assert score(["outlier"] * 2) == 0.5
    assert score(["outlier"] * 50) == reputation.MIN_REP
    assert score(["agree"] * 500) == reputation.MAX_REP


# --- API (needs the database) -----------------------------------------------

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
CAFE = (37.3336, -121.8851)


@pytest.fixture
def db():
    from app.db import conn
    from conftest import apply_migrations
    with conn() as c:
        apply_migrations(c)
        c.execute("TRUNCATE photos, checkins, cafes, users, discovered_cells, rate_limits, place_search_cache, request_timings "
                  "RESTART IDENTITY CASCADE")
        c.execute("INSERT INTO cafes (name, location) VALUES ('Philz', ST_MakePoint(%s, %s)::geography)",
                  (CAFE[1], CAFE[0]))
    return conn


def new_client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def signup(client, name="tony_n", pw="espresso-shot-9"):
    return client.post("/auth/signup", json={"username": name, "password": pw})


@needs_db
def test_signup_signin_signout(db):
    a = new_client()
    r = signup(a)
    assert r.status_code == 201 and r.json()["username"] == "tony_n"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert a.get("/me").json()["username"] == "tony_n"

    # Usernames are unique regardless of case.
    assert signup(new_client(), "TONY_N").status_code == 409

    a.post("/auth/signout")
    assert a.get("/me").json() is None

    b = new_client()
    assert b.post("/auth/signin", json={"username": "Tony_N", "password": "wrong-password"}).status_code == 401
    assert b.post("/auth/signin", json={"username": "nobody", "password": "espresso-shot-9"}).status_code == 401
    assert b.post("/auth/signin", json={"username": "Tony_N", "password": "espresso-shot-9"}).status_code == 200
    assert b.get("/me").json()["username"] == "tony_n"


@needs_db
def test_password_is_hashed_not_stored(db):
    signup(new_client())
    with db() as c:
        row = c.execute("SELECT password_hash FROM users").fetchone()
        tokens = c.execute("SELECT token_hash FROM sessions").fetchall()
    assert row["password_hash"].startswith("$argon2") and "espresso" not in row["password_hash"]
    assert all(len(t["token_hash"]) == 64 for t in tokens)


@needs_db
@pytest.mark.parametrize("name,pw,msg", [
    ("ab", "longenough1", "3-30"),
    ("has space", "longenough1", "3-30"),
    ("fine_name", "short", "at least 8"),
    ("fine_name", "FINE_NAME", "can't be your username"),
])
def test_signup_validation(db, name, pw, msg):
    r = signup(new_client(), name, pw)
    assert r.status_code == 422 and msg in r.json()["detail"]


@needs_db
def test_forged_or_expired_session_is_ignored(db):
    c = new_client()
    signup(c)
    with db() as conn_:
        conn_.execute("UPDATE sessions SET expires_at = now() - interval '1 second'")
    assert c.get("/me").json() is None
    forged = new_client()
    forged.cookies.set("bloom_session", "made-up-token")
    assert forged.get("/me").json() is None


@needs_db
def test_checkins_belong_to_the_signed_in_user(db):
    c = new_client()
    uid = signup(c).json()["id"]
    body = {"lat": CAFE[0], "lng": CAFE[1], "noise_db": 50, "user_id": 999}  # user_id from the client is ignored
    assert c.post("/cafes/1/checkins", json=body).status_code == 201
    assert new_client().post("/cafes/1/checkins", json=body).status_code == 201  # anonymous
    with db() as conn_:
        owners = [r["user_id"] for r in conn_.execute("SELECT user_id FROM checkins ORDER BY id").fetchall()]
    assert owners == [uid, None]
    assert c.get("/me").json()["blooms_planted"] == 1


@needs_db
def test_garden(db):
    c = new_client()
    assert c.put("/me/garden/1").status_code == 401  # must sign in
    signup(c)
    assert c.put("/me/garden/1").status_code == 204
    assert c.put("/me/garden/1").status_code == 204  # saving twice is fine
    assert c.put("/me/garden/999").status_code == 404
    assert [x["name"] for x in c.get("/me/garden").json()] == ["Philz"]
    assert c.get("/me/garden/ids").json() == [1]
    assert c.get("/me").json()["garden_size"] == 1
    assert c.delete("/me/garden/1").status_code == 204
    assert c.get("/me/garden").json() == []


@needs_db
def test_reputation_from_agreement(db):
    honest, liar = new_client(), new_client()
    honest_id = signup(honest, "honest").json()["id"]
    liar_id = signup(liar, "liar_liar").json()["id"]
    here = {"lat": CAFE[0], "lng": CAFE[1]}
    # Three anonymous people on different phones say it's quiet with ~50 Mbps.
    for i in range(3):
        new_client().post("/cafes/1/checkins", json={**here, "noise_db": 48 + i, "wifi_down_mbps": 50 + i,
                                                     "device_id": f"anon-{i}"})
    honest.post("/cafes/1/checkins", json={**here, "noise_db": 50, "wifi_down_mbps": 55, "device_id": "h"})
    liar.post("/cafes/1/checkins", json={**here, "noise_db": 85, "wifi_down_mbps": 900, "device_id": "l"})

    assert reputation.recompute_all() == 2
    with db() as c:
        reps = {r["id"]: r["reputation"] for r in c.execute("SELECT id, reputation FROM users").fetchall()}
    assert reps[honest_id] == 1.1   # two agreeing reports
    assert reps[liar_id] == 0.5     # two outliers

    # The liar's noise report now barely moves the cafe's reading.
    res = new_client().get("/cafes/1").json()
    assert res["attributes"]["quiet"]["label"] == "quiet"
