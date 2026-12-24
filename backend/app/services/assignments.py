"""Assignments, submissions and strict-mode state as the pages see them."""
from sqlalchemy.engine import Connection

from ..db import all_, loads, now_iso, one
from ..errors import ApiError
from .grading import is_late, tidy

LEAVE_LIMIT = 3   # strict mode: leaving the page this many times locks the day

VISIBLE = "published = 1 AND (publish_at IS NULL OR publish_at <= :now) AND (cohort IS NULL OR cohort = :cohort)"


def spec_of(a: dict) -> dict:
    return loads(a["spec"], {}) or {}


def is_strict(a: dict) -> bool:
    return bool(spec_of(a).get("strict", True))


def integrity_state(row: dict | None) -> dict:
    return {"leaves": row["leaves"] if row else 0, "pastes": row["pastes"] if row else 0,
            "locked": bool(row and row["locked_at"]), "locked_at": row["locked_at"] if row else None,
            "unlocks": row["unlocks"] if row else 0, "limit": LEAVE_LIMIT}


def integrity_row(con: Connection, uid: int, aid: str) -> dict | None:
    return one(con, "SELECT * FROM integrity WHERE user_id = :u AND assignment_id = :a", u=uid, a=aid)


def public_submission(row: dict) -> dict:
    return {
        "id": row["id"], "version": row["version"], "filename": row["filename"], "size": row["size"],
        "note": row["note"], "checks": loads(row["checks"], {}), "submitted_at": row["submitted_at"],
        "status": row["status"], "score": tidy(row["score"]), "grade": row["grade"], "feedback": row["feedback"],
        "graded_at": row["graded_at"], "marks": loads(row["marks"]),
    }


def assignment_summary(a: dict, latest: dict | None, integ: dict | None = None) -> dict:
    spec = spec_of(a)
    return {
        "strict": bool(spec.get("strict", True)), "locked": bool(integ and integ["locked_at"]),
        "id": a["id"], "day": a["day"], "title": a["title"], "subtitle": a["subtitle"],
        "total": tidy(a["total"]), "bonus": tidy(a["bonus"]), "due_at": a["due_at"], "late": is_late(a["due_at"]),
        "questions": len(spec.get("questions", [])),
        "latest": public_submission(latest) if latest else None,
    }


def visible_assignment(con: Connection, aid: str, user: dict) -> dict:
    a = one(con, "SELECT * FROM assignments WHERE id = :id AND " + VISIBLE, id=aid, now=now_iso(), cohort=user["batch"] or "")
    if not a:
        raise ApiError(404, "That assignment doesn't exist.")
    return a


def assigned_ids(con: Connection, cohort: str | None) -> list[str]:
    """Assignments a cohort's students can see now."""
    return [r["id"] for r in all_(con, "SELECT id FROM assignments WHERE " + VISIBLE, now=now_iso(), cohort=cohort or "")]


def get_assignment(con: Connection, aid: str) -> dict:
    a = one(con, "SELECT * FROM assignments WHERE id = :id", id=aid)
    if not a:
        raise ApiError(404, "That assignment doesn't exist.")
    return a


def batches(con: Connection) -> list[str]:
    """Cohort names, oldest first, plus any student batch that has no cohort row."""
    names = [r["name"] for r in all_(con, "SELECT name FROM cohorts ORDER BY created_at, name")]
    extra = [r["batch"] for r in all_(con, """SELECT DISTINCT batch FROM users WHERE role = 'student' AND batch IS NOT NULL
                                              AND batch != '' ORDER BY batch""")]
    return names + [b for b in extra if b not in names]
