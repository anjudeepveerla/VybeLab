"""Login, logout, who am I, the public leaderboard and the health check."""
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.engine import Connection

from .. import auth
from ..db import get_con, log_activity, now_iso, one, run, scalar
from ..errors import ApiError
from ..services import grading
from ..services.users import check_login_id, find_username, first_name, normalize_email

router = APIRouter()

LOGIN_ERRORS = {
    "student": "That username and password don't match. Check both and try again.",
    "mentor": "That email and login ID don't match. Check both and try again.",
    "admin": "That admin username and password don't match.",
}


@router.post("/api/login")
def login(request: Request, response: Response, data: dict = Depends(auth.json_body), con: Connection = Depends(get_con)):
    ident = str(data.get("username") or data.get("email") or "").strip()
    login_id = str(data.get("password") or data.get("login_id") or "")
    role = data.get("role") if data.get("role") in ("mentor", "admin") else "student"
    ip_key = "ip:" + (request.client.host if request.client else "?")
    user_key = "user:" + ident.lower()
    if auth.too_many_fails(con, ip_key, user_key):
        raise ApiError(429, "Too many attempts. Wait 10 minutes and try again, or ask your mentor for help.")
    if "@" in ident:
        user = one(con, "SELECT * FROM users WHERE email = :e AND active = 1", e=normalize_email(ident))
    else:
        user = find_username(con, ident)
        user = user if user and user["active"] else None
    if not user or user["role"] != role or not check_login_id(login_id, user["login_hash"]):
        auth.record_fail(ip_key, user_key)
        raise ApiError(401, LOGIN_ERRORS[role])
    auth.clear_fails(con, user_key)
    run(con, "UPDATE users SET last_login_at = :t WHERE id = :id", t=now_iso(), id=user["id"])
    log_activity(con, user["id"], "login")
    auth.start_session(con, response, user["id"])
    return {"ok": True, "name": user["name"], "role": user["role"]}


@router.post("/api/logout")
def logout(request: Request, response: Response, data: dict = Depends(auth.json_body), con: Connection = Depends(get_con)):
    auth.end_session(con, request, response)
    return {"ok": True}


@router.get("/api/me")
def me(request: Request, con: Connection = Depends(get_con)):
    user = auth.session_user(con, request)
    if not user:
        return {"user": None}
    return {"user": {"name": user["name"], "email": user["email"], "batch": user["batch"], "username": user["student_id"],
                     "first_name": first_name(user["name"]), "role": user["role"]}}


@router.get("/api/leaderboard")
def public_leaderboard(con: Connection = Depends(get_con)):
    return grading.public_leaderboard(con)


@router.get("/health")
def health(con: Connection = Depends(get_con)):
    scalar(con, "SELECT 1")
    return {"ok": True}
