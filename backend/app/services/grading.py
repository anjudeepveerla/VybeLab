"""Grade scale, number tidying, times, and the leaderboard. The only place these rules live."""
import math
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.engine import Connection

from ..config import settings
from ..db import all_

MINUS = "−"


def grade_letter(pct):
    """A+ 97-100, A 93-96, A− 90-92, B 80-89, C 70-79, D 60-69, F below 60."""
    if pct is None:
        return None
    return ("A+" if pct >= 97 else "A" if pct >= 93 else "A" + MINUS if pct >= 90 else
            "B" if pct >= 80 else "C" if pct >= 70 else "D" if pct >= 60 else "F")


def num(value):
    """A finite number rounded to 2 places, or None."""
    if isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return round(v, 2) if math.isfinite(v) else None


def tidy(v):
    """28.0 -> 28, 2.5 -> 2.5, None -> None."""
    if v is None:
        return None
    return int(v) if float(v).is_integer() else round(float(v), 2)


def pct(a, b):
    return round(a / b * 100, 1) if b else None


# ---------- times ----------

def local_zone():
    try:
        return ZoneInfo(settings().app_timezone)
    except Exception:
        return timezone.utc


def parse_iso(value):
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def iso_utc(d: datetime) -> str:
    return d.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def is_late(due_at) -> bool:
    d = parse_iso(due_at) if due_at else None
    return bool(d and datetime.now(timezone.utc) > d)


def week_start() -> datetime:
    """Monday 00:00 of this week, in the app's time zone."""
    now = datetime.now(local_zone())
    return (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


# ---------- leaderboard ----------

def _board(con: Connection, since=None, until=None, batch=None) -> list[dict]:
    rows = all_(con, """SELECT s.user_id, s.assignment_id, s.score, s.graded_at, a.total, a.cohort, u.name, u.batch
                        FROM submissions s JOIN users u ON u.id = s.user_id JOIN assignments a ON a.id = s.assignment_id
                        WHERE u.role = 'student' AND u.active = 1 AND s.status = 'graded' AND s.score IS NOT NULL""")
    picked = []
    for r in rows:
        at = parse_iso(r["graded_at"])
        if since and (not at or at < since):
            continue
        if until and (not at or at >= until):
            continue
        if batch and (r["batch"] or "") != batch:
            continue
        picked.append(r)
    totals = {r["assignment_id"]: r["total"] for r in picked}
    owner = {r["assignment_id"]: r["cohort"] for r in picked}   # None = every cohort
    # work the mentor hasn't reviewed yet doesn't count against the student
    waiting = {(r["user_id"], r["assignment_id"]) for r in all_(
        con, "SELECT user_id, assignment_id FROM submissions WHERE status = 'submitted'")}
    people: dict[int, dict] = {}
    for r in picked:
        p = people.setdefault(r["user_id"], {"user_id": r["user_id"], "name": r["name"], "batch": r["batch"],
                                             "graded": 0, "earned": 0.0, "raw": 0.0})
        p["graded"] += 1
        p["earned"] += min(r["score"], r["total"])   # bonus can make up lost marks, not go past 100%
        p["raw"] += r["score"]
    out = []
    for uid, p in people.items():
        counted = [aid for aid in totals if (uid, aid) not in waiting and owner[aid] in (None, p["batch"])]
        possible = sum(totals[aid] for aid in counted)
        percent = p["earned"] / possible * 100 if possible else 0
        p.update(of=len(counted), possible=tidy(possible), earned=round(p["earned"], 2), score=round(percent, 1),
                 grade=grade_letter(percent))
        out.append(p)
    out.sort(key=lambda p: (-p["score"], -p["raw"], -p["graded"], p["name"].lower()))
    for i, p in enumerate(out):
        p["rank"] = i + 1
        p["raw"] = tidy(p["raw"])
    return out


def leaderboard(con: Connection, period="all", batch=None) -> list[dict]:
    """Ranked students. Score = marks earned / marks available across assignments graded in the period.

    Missing work counts as 0, but an upload still waiting for review isn't counted until it's graded.
    Each assignment counts up to its total; bonus marks above that only break ties.
    'move' compares with the ranking a week earlier (all time) or last week's ranking (this week)."""
    now = datetime.now(timezone.utc)
    if period == "week":
        start = week_start()
        board = _board(con, since=start, batch=batch)
        before = _board(con, since=start - timedelta(days=7), until=start, batch=batch)
    else:
        board = _board(con, batch=batch)
        before = _board(con, until=now - timedelta(days=7), batch=batch)
    prev = {p["user_id"]: p["rank"] for p in before}
    for p in board:
        p["move"] = prev[p["user_id"]] - p["rank"] if p["user_id"] in prev else None
    return board


_cache: dict = {}
_cache_lock = threading.Lock()


def public_leaderboard(con: Connection) -> dict:
    """Top 10, first name and last initial. Cached: it's the busiest page nobody logs in for."""
    with _cache_lock:
        hit = _cache.get("board")
        if hit and hit[0] > time.monotonic():
            return hit[1]

    def rows(board):
        from .users import short_name
        return [{"name": short_name(p["name"]), "graded": "%d/%d" % (p["graded"], p["of"]), "score": p["score"],
                 "grade": p["grade"], "move": p["move"]} for p in board[:10]]

    out = {"week": rows(leaderboard(con, "week")), "all": rows(leaderboard(con, "all"))}
    with _cache_lock:
        _cache["board"] = (time.monotonic() + settings().leaderboard_cache_seconds, out)
    return out


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()
