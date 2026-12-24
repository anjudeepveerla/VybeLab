"""Numbers for the admin panel and the mentor dashboard: students, cohorts, mentors, assignments, activity.

There is one submission row per student and assignment (the newest), so no "latest version" filter is needed."""
from datetime import datetime, timedelta, timezone

from sqlalchemy.engine import Connection

from ..db import all_, loads, now_iso, one
from ..errors import ApiError
from .assignments import assigned_ids
from .grading import MINUS, grade_letter, local_zone, parse_iso, pct, tidy
from .users import count


def user_names(con: Connection) -> dict:
    return {r["id"]: (r["name"], r["role"]) for r in all_(con, "SELECT id, name, role FROM users")}


# ---------- students ----------

def student_rows(con: Connection, cohort: str | None = None) -> list[dict]:
    subs: dict[int, list] = {}
    for r in all_(con, """SELECT s.user_id, s.assignment_id, s.status, s.score, s.submitted_at, a.total
                          FROM submissions s JOIN assignments a ON a.id = s.assignment_id"""):
        subs.setdefault(r["user_id"], []).append(r)
    integ = {r["user_id"]: r for r in all_(con, """SELECT user_id, SUM(leaves) AS l, SUM(pastes) AS p,
                                                    SUM(CASE WHEN locked_at IS NOT NULL THEN 1 ELSE 0 END) AS k
                                                    FROM integrity GROUP BY user_id""")}
    assigned: dict = {}
    out = []
    for u in all_(con, """SELECT * FROM users WHERE role = 'student' AND (:c IS NULL OR batch = :c)
                          ORDER BY batch, name""", c=cohort):
        if u["batch"] not in assigned:
            assigned[u["batch"]] = len(assigned_ids(con, u["batch"]))
        mine = subs.get(u["id"], [])
        graded = [s for s in mine if s["status"] == "graded" and s["score"] is not None and s["total"]]
        avg = round(sum(min(s["score"], s["total"]) / s["total"] for s in graded) / len(graded) * 100, 1) if graded else None
        i = integ.get(u["id"])
        out.append({
            "id": u["id"], "name": u["name"], "username": u["student_id"], "email": u["email"], "cohort": u["batch"],
            "active": bool(u["active"]), "created_at": u["created_at"], "last_login_at": u["last_login_at"],
            "assigned": assigned[u["batch"]], "submitted": len(mine), "graded": len(graded),
            "to_review": sum(1 for s in mine if s["status"] == "submitted"),
            "returned": sum(1 for s in mine if s["status"] == "returned"),
            "average": avg, "grade": grade_letter(avg) if avg is not None else None,
            "completion": pct(len(mine), assigned[u["batch"]]),
            "last_submitted": max((s["submitted_at"] for s in mine), default=None),
            "leaves": int(i["l"] or 0) if i else 0, "pastes": int(i["p"] or 0) if i else 0, "locked": int(i["k"] or 0) if i else 0,
        })
    return out


# ---------- cohorts ----------

def get_cohort_by_id(con: Connection, cid: int) -> dict:
    c = one(con, "SELECT * FROM cohorts WHERE id = :id", id=cid)
    if not c:
        raise ApiError(404, "That cohort doesn't exist. It may have been deleted.")
    return c


def cohort_rows(con: Connection) -> list[dict]:
    students = student_rows(con)
    own = {r["cohort"]: r["n"] for r in all_(con, "SELECT cohort, COUNT(*) AS n FROM assignments WHERE cohort IS NOT NULL GROUP BY cohort")}
    out = []
    for c in all_(con, "SELECT * FROM cohorts ORDER BY created_at, name"):
        mine = [s for s in students if s["cohort"] == c["name"]]
        act = [s for s in mine if s["active"]]
        assigned = len(assigned_ids(con, c["name"]))
        submitted = sum(s["submitted"] for s in act)
        graded = sum(s["graded"] for s in act)
        avgs = [s["average"] for s in act if s["average"] is not None]
        out.append({
            "id": c["id"], "name": c["name"], "code": c["code"], "created_at": c["created_at"],
            "students": len(act), "inactive": len(mine) - len(act), "assigned": assigned,
            "own_assignments": own.get(c["name"], 0),
            "submitted": submitted, "graded": graded, "to_review": sum(s["to_review"] for s in act),
            "completion": pct(submitted, assigned * len(act)), "average": round(sum(avgs) / len(avgs), 1) if avgs else None,
            "locked": sum(s["locked"] for s in act), "leaves": sum(s["leaves"] for s in act),
        })
    return out


def cohort_detail(con: Connection, cid: int) -> dict:
    c = get_cohort_by_id(con, cid)
    summary = next(r for r in cohort_rows(con) if r["id"] == cid)
    students = student_rows(con, c["name"])
    assignments = [a for a in assignment_rows(con) if a["cohort"] in (None, c["name"])]
    for a in assignments:   # this cohort's numbers only
        rows = all_(con, """SELECT s.status, s.score FROM submissions s JOIN users u ON u.id = s.user_id
                            WHERE s.assignment_id = :a AND u.batch = :b AND u.active = 1""", a=a["id"], b=c["name"])
        sc = [r["score"] for r in rows if r["status"] == "graded" and r["score"] is not None]
        a.update(submitted=len(rows), graded=len(sc), to_review=sum(1 for r in rows if r["status"] == "submitted"),
                 average=pct(sum(min(s, a["total"]) for s in sc) / len(sc), a["total"]) if sc else None,
                 students=summary["students"])
    return {"cohort": summary, "students": students, "assignments": assignments,
            "cohorts": [r["name"] for r in all_(con, "SELECT name FROM cohorts ORDER BY created_at, name")]}


# ---------- mentors ----------

def mentor_rows(con: Connection) -> list[dict]:
    week = (datetime.now(timezone.utc) - timedelta(days=7)).replace(microsecond=0).isoformat()
    out = []
    for u in all_(con, "SELECT * FROM users WHERE role = 'mentor' ORDER BY active DESC, name"):
        graded = all_(con, "SELECT submitted_at, graded_at FROM submissions WHERE graded_by = :m AND status = 'graded'", m=u["id"])
        waits = []
        for r in graded:
            a, b = parse_iso(r["submitted_at"]), parse_iso(r["graded_at"])
            if a and b and b >= a:
                waits.append((b - a).total_seconds() / 3600)
        acts = {r["kind"]: r["n"] for r in all_(con, "SELECT kind, COUNT(*) AS n FROM activity WHERE user_id = :m GROUP BY kind", m=u["id"])}
        out.append({
            "id": u["id"], "name": u["name"], "email": u["email"], "active": bool(u["active"]),
            "created_at": u["created_at"], "last_login_at": u["last_login_at"],
            "days_created": count(con, "SELECT COUNT(*) FROM assignments WHERE created_by = :m", m=u["id"]),
            "days_updated": acts.get("assignment_updated", 0),
            "graded": len(graded),
            "returned": count(con, "SELECT COUNT(*) FROM submissions WHERE graded_by = :m AND status = 'returned'", m=u["id"]),
            "graded_7d": sum(1 for r in graded if (r["graded_at"] or "") >= week),
            "avg_hours": round(sum(waits) / len(waits), 1) if waits else None,
            "unlocks": acts.get("unlocked", 0), "students_added": acts.get("student_added", 0),
            "logins": acts.get("login", 0),
        })
    return out


def mentor_detail(con: Connection, mid: int) -> dict:
    u = one(con, "SELECT * FROM users WHERE id = :id AND role = 'mentor'", id=mid)
    if not u:
        raise ApiError(404, "That mentor doesn't exist.")
    summary = next(r for r in mentor_rows(con) if r["id"] == mid)
    per_day = all_(con, """SELECT a.id, a.day, a.title, a.cohort, COUNT(s.id) AS n,
                                  AVG(CASE WHEN s.status = 'graded' THEN s.score * 100.0 / a.total END) AS avg
                           FROM submissions s JOIN assignments a ON a.id = s.assignment_id
                           WHERE s.graded_by = :m GROUP BY a.id, a.day, a.title, a.cohort ORDER BY a.day""", m=mid)
    created = all_(con, """SELECT id, day, title, cohort, created_at, published, publish_at FROM assignments
                           WHERE created_by = :m ORDER BY day""", m=mid)
    daily = daily_counts([r["graded_at"] for r in all_(
        con, "SELECT graded_at FROM submissions WHERE graded_by = :m AND graded_at IS NOT NULL", m=mid)])
    return {"mentor": summary, "per_assignment": per_day, "created": created, "daily": daily,
            "activity": activity_rows(con, limit=200, user_id=mid)}


# ---------- assignments ----------

def assignment_rows(con: Connection) -> list[dict]:
    names = user_names(con)
    nowi = now_iso()
    out = []
    for a in all_(con, "SELECT * FROM assignments ORDER BY COALESCE(cohort, ''), day, id"):
        rows = all_(con, "SELECT status, score FROM submissions WHERE assignment_id = :a", a=a["id"])
        sc = [r["score"] for r in rows if r["status"] == "graded" and r["score"] is not None]
        spec = loads(a["spec"], {})
        state = "draft" if not a["published"] else "scheduled" if a["publish_at"] and a["publish_at"] > nowi else "open"
        out.append({
            "id": a["id"], "day": a["day"], "title": a["title"], "cohort": a["cohort"], "total": tidy(a["total"]),
            "bonus": tidy(a["bonus"]), "questions": len(spec.get("questions", [])), "strict": bool(spec.get("strict", True)),
            "due_at": a["due_at"], "publish_at": a["publish_at"], "state": state, "worksheet": bool(a["worksheet"]),
            "created_by": names.get(a["created_by"], (None,))[0], "created_at": a["created_at"],
            "updated_by": names.get(a["updated_by"], (None,))[0], "updated_at": a["updated_at"],
            "submitted": len(rows), "graded": len(sc), "to_review": sum(1 for r in rows if r["status"] == "submitted"),
            "average": pct(sum(min(s, a["total"]) for s in sc) / len(sc), a["total"]) if sc else None,
        })
    return out


# ---------- activity and overview ----------

KIND_TEXT = {
    "login": "logged in", "assignment_created": "created", "assignment_updated": "edited", "worksheet_uploaded": "uploaded a worksheet for",
    "graded": "graded", "returned": "sent back", "unlocked": "unlocked a day for", "student_added": "added student",
    "students_imported": "imported", "password_reset": "gave a new password to", "student_deactivated": "deactivated",
    "student_reactivated": "reactivated", "student_moved": "moved", "student_deleted": "deleted student",
    "cohort_created": "created cohort", "cohort_renamed": "renamed cohort", "cohort_deleted": "deleted cohort",
    "mentor_added": "added mentor", "mentor_password_reset": "gave a new login ID to", "mentor_deactivated": "deactivated mentor",
    "mentor_reactivated": "reactivated mentor", "admin_password_changed": "changed the admin password",
}


def activity_rows(con: Connection, limit=50, user_id=None, kind="") -> list[dict]:
    names = user_names(con)
    sql = "SELECT * FROM activity WHERE 1 = 1"
    params: dict = {"limit": int(limit)}
    if user_id:
        sql += " AND user_id = :u"
        params["u"] = user_id
    if kind:
        sql += " AND kind = :k"
        params["k"] = kind
    elif not user_id:   # skip student logins
        sql += " AND NOT (kind = 'login' AND user_id NOT IN (SELECT id FROM users WHERE role IN ('mentor', 'admin')))"
    sql += " ORDER BY id DESC LIMIT :limit"
    out = []
    for r in all_(con, sql, **params):
        name, role = names.get(r["user_id"], ("Someone (removed)", ""))
        out.append({"at": r["at"], "who": name, "role": role, "kind": r["kind"],
                    "text": KIND_TEXT.get(r["kind"], r["kind"].replace("_", " ")), "detail": r["detail"]})
    return out


def daily_counts(times: list, days=30) -> list[dict]:
    """Counts per local day for the last `days` days, oldest first."""
    zone = local_zone()
    today = datetime.now(zone).date()
    keys = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    counts = dict.fromkeys(keys, 0)
    for iso in times:
        d = parse_iso(iso)
        if d:
            k = d.astimezone(zone).date().isoformat()
            if k in counts:
                counts[k] += 1
    return [{"day": k, "n": counts[k]} for k in keys]


def overview(con: Connection) -> dict:
    students = student_rows(con)
    act = [s for s in students if s["active"]]
    graded_rows = all_(con, """SELECT s.score, a.total, s.grade FROM submissions s JOIN assignments a ON a.id = s.assignment_id
                               WHERE s.status = 'graded' AND s.score IS NOT NULL""")
    grades: dict = {}
    for r in graded_rows:
        g = (r["grade"] or "").replace(MINUS, "-")
        grades[g] = grades.get(g, 0) + 1
    avg = round(sum(min(r["score"], r["total"]) / r["total"] for r in graded_rows if r["total"]) / len(graded_rows) * 100, 1) if graded_rows else None
    status = {r["status"]: r["n"] for r in all_(con, "SELECT status, COUNT(*) AS n FROM submissions GROUP BY status")}
    integ = one(con, """SELECT COALESCE(SUM(leaves), 0) AS l, COALESCE(SUM(pastes), 0) AS p,
                               COALESCE(SUM(CASE WHEN locked_at IS NOT NULL THEN 1 ELSE 0 END), 0) AS k FROM integrity""")
    mentors = mentor_rows(con)
    week = (datetime.now(timezone.utc) - timedelta(days=7)).replace(microsecond=0).isoformat()
    return {
        "kpis": {
            "cohorts": count(con, "SELECT COUNT(*) FROM cohorts"),
            "students": len(act), "inactive_students": len(students) - len(act),
            "mentors": sum(1 for m in mentors if m["active"]),
            "assignments": count(con, "SELECT COUNT(*) FROM assignments WHERE published = 1"),
            "scheduled": count(con, "SELECT COUNT(*) FROM assignments WHERE published = 1 AND publish_at > :n", n=now_iso()),
            "submissions": sum(status.values()), "to_review": status.get("submitted", 0), "graded": status.get("graded", 0),
            "returned": status.get("returned", 0), "average": avg,
            "active_7d": sum(1 for s in act if (s["last_login_at"] or "") >= week),
            "leaves": int(integ["l"]), "pastes": int(integ["p"]), "locked": int(integ["k"]),
        },
        "daily": {
            "submitted": daily_counts([r["submitted_at"] for r in all_(con, "SELECT submitted_at FROM submissions")]),
            "graded": daily_counts([r["graded_at"] for r in all_(
                con, "SELECT graded_at FROM submissions WHERE status = 'graded' AND graded_at IS NOT NULL")]),
        },
        "grades": [{"grade": g, "n": grades.get(g, 0)} for g in ("A+", "A", "A-", "B", "C", "D", "F")],
        "cohorts": cohort_rows(con),
        "mentors": mentors,
        "top": sorted([s for s in act if s["average"] is not None], key=lambda s: (-s["average"], -s["graded"]))[:5],
        "attention": sorted([s for s in act if s["locked"] or (s["assigned"] and (s["completion"] or 0) < 50)],
                            key=lambda s: (-s["locked"], s["completion"] or 0))[:8],
        "activity": activity_rows(con, limit=20),
    }
