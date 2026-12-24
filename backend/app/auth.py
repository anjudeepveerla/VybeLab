"""Sessions, role guards, login rate limits and request-body reading."""
import hashlib
import json
import secrets
import time

from fastapi import Depends, Request, Response
from sqlalchemy.engine import Connection

from .config import settings
from .db import engine, get_con, insert, one, run
from .errors import ApiError

COOKIE = "vl_session"
MAX_BODY = 15 * 1024 * 1024        # a 10 MB notebook as base64, plus JSON
FAIL_WINDOW = 600                  # 10 minutes
USER_FAIL_LIMIT = 8                # failed logins per username in the window
IP_FAIL_LIMIT = 60                 # per address: a classroom shares one, so this is higher


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def session_seconds() -> int:
    return settings().session_days * 24 * 3600


# ---------- request body ----------

async def json_body(request: Request) -> dict:
    """The JSON object a page sent. Every write needs the X-VybeLab header, which another site can't set."""
    if request.headers.get("x-vybelab") != "1":
        raise ApiError(403, "Request blocked.")
    try:
        length = int(request.headers.get("content-length") or 0)
    except ValueError:
        raise ApiError(400, "Bad request.")
    if length > MAX_BODY:
        raise ApiError(413, "That file is too large. Notebooks can be up to 10 MB.")
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise ApiError(413, "That file is too large. Notebooks can be up to 10 MB.")
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        raise ApiError(400, "Bad request.")
    if not isinstance(data, dict):
        raise ApiError(400, "Bad request.")
    return data


# ---------- sessions ----------

def start_session(con: Connection, response: Response, user_id: int) -> None:
    token = secrets.token_urlsafe(32)
    run(con, "DELETE FROM sessions WHERE expires_at < :now", now=time.time())
    insert(con, "sessions", token_hash=token_hash(token), user_id=user_id, expires_at=time.time() + session_seconds())
    response.set_cookie(COOKIE, token, max_age=session_seconds(), path="/", httponly=True, samesite="lax",
                        secure=settings().secure_cookie)


def end_session(con: Connection, request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        run(con, "DELETE FROM sessions WHERE token_hash = :t", t=token_hash(token))
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax", secure=settings().secure_cookie)


def session_user(con: Connection, request: Request) -> dict | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    return one(con, """SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
                       WHERE s.token_hash = :t AND s.expires_at > :now AND u.active = 1""",
               t=token_hash(token), now=time.time())


def current_user(con: Connection, request: Request, role: str | None) -> dict:
    if not request.cookies.get(COOKIE):
        raise ApiError(401, "Please log in.")
    user = session_user(con, request)
    if not user:
        raise ApiError(401, "Your session has ended. Please log in again.")
    if role and user["role"] != role and not (role == "mentor" and user["role"] == "admin"):   # the admin can use the mentor tools
        raise ApiError(403, "This page is for %ss." % role)
    return user


def student_user(request: Request, con: Connection = Depends(get_con)) -> dict:
    return current_user(con, request, "student")


def mentor_user(request: Request, con: Connection = Depends(get_con)) -> dict:
    return current_user(con, request, "mentor")


def admin_user(request: Request, con: Connection = Depends(get_con)) -> dict:
    return current_user(con, request, "admin")


# ---------- login rate limit (kept in the database, so a restart doesn't reset it) ----------

def too_many_fails(con: Connection, *keys: str) -> bool:
    cutoff = time.time() - FAIL_WINDOW
    for k in keys:
        n = one(con, "SELECT COUNT(*) AS n FROM login_failures WHERE fail_key = :k AND at > :c", k=k, c=cutoff)
        if n and n["n"] >= (IP_FAIL_LIMIT if k.startswith("ip:") else USER_FAIL_LIMIT):
            return True
    return False


def record_fail(*keys: str) -> None:
    """Saved in its own transaction: the request's transaction rolls back when the login is refused."""
    with engine().begin() as con:
        for k in keys:
            insert(con, "login_failures", fail_key=k[:200], at=time.time())


def clear_fails(con: Connection, *keys: str) -> None:
    for k in keys:
        run(con, "DELETE FROM login_failures WHERE fail_key = :k", k=k)
