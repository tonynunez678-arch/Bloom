"""Accounts: sign up, sign in, sign out, and who is signed in.

Passwords are hashed with Argon2. Signing in sets a random session token in
an HttpOnly cookie (scripts on the page can't read it); only its SHA-256 is
stored. The cookie is SameSite=Lax, so other sites can't make the browser
send it with a POST. Set COOKIE_SECURE=on when serving over HTTPS.
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import ratelimit
from .db import conn
from .ratelimit import Limit

router = APIRouter(tags=["accounts"])

COOKIE = "bloom_session"
SESSION_DAYS = 30
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "off").lower() in ("1", "on", "true")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,30}$")
MIN_PASSWORD = 8

SIGNUP = Limit("signup", 5, 3600)
SIGNIN = Limit("signin", 10, 600)

_hasher = PasswordHasher()
# Verifying against this when the username doesn't exist takes as long as a
# real check, so response time doesn't reveal which usernames exist.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


class Credentials(BaseModel):
    username: str = Field(max_length=30)
    password: str = Field(max_length=200)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _start_session(response: Response, user_id: int) -> None:
    token = secrets.token_urlsafe(32)
    with conn() as c:
        c.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, now() + %s)",
                  (_token_hash(token), user_id, timedelta(days=SESSION_DAYS)))
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=COOKIE_SECURE, path="/")


def current_user(request: Request) -> dict | None:
    """The signed-in user, or None. Use as a FastAPI dependency."""
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    with conn() as c:
        return c.execute(
            """SELECT u.id, u.username, u.reputation FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = %s AND s.expires_at > now()""", (_token_hash(token),)).fetchone()


def require_user(user: dict | None = Depends(current_user)) -> dict:
    if user is None:
        raise HTTPException(401, "Sign in first.")
    return user


@router.post("/auth/signup", status_code=201)
def signup(body: Credentials, request: Request, response: Response):
    ratelimit.check(request, SIGNUP)
    username = body.username.strip()
    if not USERNAME_RE.match(username):
        raise HTTPException(422, "Usernames are 3-30 letters, numbers or underscores.")
    if len(body.password) < MIN_PASSWORD:
        raise HTTPException(422, f"Passwords need at least {MIN_PASSWORD} characters.")
    if body.password.lower() == username.lower():
        raise HTTPException(422, "Your password can't be your username.")
    with conn() as c:
        row = c.execute(
            """INSERT INTO users (display_name, username, password_hash) VALUES (%s, %s, %s)
               ON CONFLICT ((lower(username))) DO NOTHING RETURNING id, username, reputation""",
            (username, username, _hasher.hash(body.password))).fetchone()
    if row is None:
        raise HTTPException(409, "That username is taken.")
    _start_session(response, row["id"])
    return row


@router.post("/auth/signin")
def signin(body: Credentials, request: Request, response: Response):
    ratelimit.check(request, SIGNIN)
    with conn() as c:
        user = c.execute("SELECT id, username, reputation, password_hash FROM users WHERE lower(username) = lower(%s)",
                         (body.username.strip(),)).fetchone()
    try:
        _hasher.verify(user["password_hash"] if user and user["password_hash"] else _DUMMY_HASH, body.password)
        ok = user is not None and user["password_hash"] is not None
    except (VerifyMismatchError, InvalidHashError):
        ok = False
    if not ok:
        raise HTTPException(401, "Wrong username or password.")
    if _hasher.check_needs_rehash(user["password_hash"]):
        with conn() as c:
            c.execute("UPDATE users SET password_hash = %s WHERE id = %s", (_hasher.hash(body.password), user["id"]))
    _start_session(response, user["id"])
    return {"id": user["id"], "username": user["username"], "reputation": user["reputation"]}


@router.post("/auth/signout", status_code=204)
def signout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        with conn() as c:
            c.execute("DELETE FROM sessions WHERE token_hash = %s", (_token_hash(token),))
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
def me(user: dict | None = Depends(current_user)):
    """Who's signed in (null if nobody), with their stats."""
    if user is None:
        return None
    with conn() as c:
        stats = c.execute(
            """SELECT (SELECT count(*) FROM checkins WHERE user_id = %(u)s) AS blooms_planted,
                      (SELECT count(*) FROM garden WHERE user_id = %(u)s) AS garden_size""",
            {"u": user["id"]}).fetchone()
    return {**user, **stats}
