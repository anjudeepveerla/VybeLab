"""Admin panel API: cohorts, students, mentors, assignments, activity and CSV downloads. Every route needs an admin."""
import re

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Connection

from .. import auth
from ..config import settings
from ..db import all_, dumps, get_con, insert, log_activity, now_iso, one, run
from ..errors import ApiError, not_found
from ..services import stats
from ..services.csv_io import csv_response, parse_csv, stamp
from ..services.users import (add_cohort, add_user, check_login_id, clean_name, cohort_names, delete_student,
                              get_cohort, hash_password, reset_login)

router = APIRouter(prefix="/api/admin")
Admin = Depends(auth.admin_user)
Con = Depends(get_con)
Body = Depends(auth.json_body)


# ---------- reading ----------

@router.get("/overview")
def overview(admin: dict = Admin, con: Connection = Con):
    out = stats.overview(con)
    first = settings().vybelab_admin_password
    out["first_password"] = bool(first) and check_login_id(first, admin["login_hash"])
    return out


@router.get("/cohorts")
def cohorts(admin: dict = Admin, con: Connection = Con):
    return {"cohorts": stats.cohort_rows(con)}


@router.get("/cohorts/{cid}")
def cohort(cid: int, admin: dict = Admin, con: Connection = Con):
    return stats.cohort_detail(con, cid)


@router.get("/students")
def students(cohort: str = "", admin: dict = Admin, con: Connection = Con):
    return {"students": stats.student_rows(con, cohort.strip()[:120] or None), "cohorts": cohort_names(con)}


@router.get("/mentors")
def mentors(admin: dict = Admin, con: Connection = Con):
    return {"mentors": stats.mentor_rows(con)}


@router.get("/mentors/{mid}")
def mentor(mid: int, admin: dict = Admin, con: Connection = Con):
    return stats.mentor_detail(con, mid)


@router.get("/assignments")
def assignments(admin: dict = Admin, con: Connection = Con):
    return {"assignments": stats.assignment_rows(con), "cohorts": cohort_names(con)}


@router.get("/activity")
def activity(kind: str = "", admin: dict = Admin, con: Connection = Con):
    return {"activity": stats.activity_rows(con, limit=300, kind=kind.strip()[:120])}


# ---------- cohorts ----------

def create_cohort(con: Connection, user: dict, data: dict) -> JSONResponse:
    try:
        c = add_cohort(con, data.get("name"), data.get("code"))
    except ValueError as e:
        raise ApiError(400, str(e))
    log_activity(con, user["id"], "cohort_created", "%s (%s)" % (c["name"], c["code"]))
    return JSONResponse({"id": c["id"], "name": c["name"], "code": c["code"]}, status_code=201)


def import_students(con: Connection, user: dict, cohort: dict, data: dict) -> dict:
    text = str(data.get("csv") or "")
    if len(text) > 2_000_000:
        raise ApiError(413, "That file is too large. Keep it under 2 MB.")
    created, problems = [], []
    for line, r in parse_csv(text):
        try:   # add_user checks everything before it writes, so a bad row leaves nothing behind
            row = add_user(con, r["name"], r["email"], cohort["name"], role="student",
                           student_id=r["username"], password=r["password"])
            created.append({"line": line, "name": row[0], "email": row[1], "username": row[5], "password": row[3],
                            "made_password": not r["password"], "made_username": not r["username"]})
        except ValueError as e:
            problems.append({"line": line, "name": r["name"], "error": str(e)})
    if created:
        log_activity(con, user["id"], "students_imported", "%d students into %s" % (len(created), cohort["name"]))
    return {"cohort": cohort["name"], "created": created, "problems": problems}


@router.post("/cohorts")
def cohort_create(data: dict = Body, admin: dict = Admin, con: Connection = Con):
    return create_cohort(con, admin, data)


@router.post("/cohorts/{cid}/{action}")
def cohort_action(cid: int, action: str, data: dict = Body, admin: dict = Admin, con: Connection = Con):
    if action not in ("rename", "delete", "import", "students"):
        raise not_found()
    cohort = stats.get_cohort_by_id(con, cid)
    if action == "import":
        return import_students(con, admin, cohort, data)
    if action == "students":
        try:
            row = add_user(con, data.get("name"), data.get("email"), cohort["name"], role="student",
                           student_id=data.get("username"), password=data.get("password"))
        except ValueError as e:
            raise ApiError(400, str(e))
        log_activity(con, admin["id"], "student_added", "%s (%s) in %s" % (row[0], row[5], cohort["name"]))
        return JSONResponse({"name": row[0], "email": row[1], "username": row[5], "password": row[3],
                             "cohort": cohort["name"]}, status_code=201)
    if action == "rename":
        name = clean_name(data.get("name"), 40)
        if not name:
            raise ApiError(400, "Give the cohort a name.")
        if one(con, "SELECT 1 FROM cohorts WHERE name_lc = :n AND id != :id", n=name.lower(), id=cohort["id"]):
            raise ApiError(400, "There is already a cohort called %s." % name)
        run(con, "UPDATE cohorts SET name = :n, name_lc = :lc WHERE id = :id", n=name, lc=name.lower(), id=cohort["id"])
        run(con, "UPDATE users SET batch = :n WHERE batch = :o", n=name, o=cohort["name"])
        run(con, "UPDATE assignments SET cohort = :n WHERE cohort = :o", n=name, o=cohort["name"])
        log_activity(con, admin["id"], "cohort_renamed", "%s to %s" % (cohort["name"], name))
        return {"id": cohort["id"], "name": name}
    return delete_cohort(con, admin, cohort, data)


def delete_cohort(con: Connection, admin: dict, cohort: dict, data: dict) -> dict:
    if str(data.get("confirm") or "").strip().lower() != cohort["name"].lower():
        raise ApiError(400, "Type the cohort's name, %s, to confirm." % cohort["name"])
    users = all_(con, "SELECT * FROM users WHERE role = 'student' AND batch = :b", b=cohort["name"])
    own = all_(con, "SELECT * FROM assignments WHERE cohort = :b", b=cohort["name"])
    uids = [u["id"] for u in users]
    aids = [a["id"] for a in own]
    # A backup first, in the database (the server's disk may not survive a redeploy). Notebook bytes aren't copied.
    pick = lambda table, col, ids: [r for i in ids for r in all_(con, f"SELECT * FROM {table} WHERE {col} = :v", v=i)]
    payload = {
        "cohort": cohort, "students": users, "assignments": own,
        "submissions": pick("submissions", "user_id", uids) + [s for s in pick("submissions", "assignment_id", aids)
                                                                 if s["user_id"] not in uids],
        "drafts": pick("drafts", "user_id", uids), "integrity": pick("integrity", "user_id", uids),
    }
    backup_id = insert(con, "cohort_backups", cohort_name=cohort["name"], payload=dumps(payload), created_at=now_iso())
    backup = "cohort backup #%d" % backup_id
    for uid in uids:
        delete_student(con, uid)
    for aid in aids:
        run(con, "DELETE FROM submission_files WHERE submission_id IN (SELECT id FROM submissions WHERE assignment_id = :a)", a=aid)
        for table in ("submissions", "drafts", "integrity"):
            run(con, f"DELETE FROM {table} WHERE assignment_id = :a", a=aid)
        run(con, "DELETE FROM assignments WHERE id = :a", a=aid)
    for a in own:   # the day sheets mentors uploaded for those assignments
        if a["worksheet"]:
            run(con, "DELETE FROM worksheet_files WHERE name = :n", n=a["worksheet"])
    run(con, "DELETE FROM cohorts WHERE id = :id", id=cohort["id"])
    log_activity(con, admin["id"], "cohort_deleted", "%s: %d students, %d assignments (backup %s)" % (cohort["name"], len(users), len(own), backup))
    return {"ok": True, "students": len(users), "assignments": len(own), "backup": backup}


# ---------- students ----------

@router.post("/students/{uid}/{action}")
def student_action(uid: int, action: str, data: dict = Body, admin: dict = Admin, con: Connection = Con):
    if action not in ("password", "active", "delete", "move"):
        raise not_found()
    u = one(con, "SELECT * FROM users WHERE id = :id AND role = 'student'", id=uid)
    if not u:
        raise ApiError(404, "That student doesn't exist.")
    who = "%s (%s)" % (u["name"], u["student_id"])
    if action == "password":
        try:
            row = reset_login(con, u, data.get("password"))
        except ValueError as e:
            raise ApiError(400, str(e))
        log_activity(con, admin["id"], "password_reset", who)
        return {"name": u["name"], "username": u["student_id"], "password": row[3]}
    if action == "active":
        on = 1 if data.get("active") else 0
        run(con, "UPDATE users SET active = :a WHERE id = :id", a=on, id=uid)
        if not on:
            run(con, "DELETE FROM sessions WHERE user_id = :id", id=uid)
        log_activity(con, admin["id"], "student_reactivated" if on else "student_deactivated", who)
        return {"ok": True, "active": bool(on)}
    if action == "move":
        c = get_cohort(con, data.get("cohort"))
        if not c:
            raise ApiError(400, "Choose a cohort to move them to.")
        run(con, "UPDATE users SET batch = :b WHERE id = :id", b=c["name"], id=uid)
        log_activity(con, admin["id"], "student_moved", "%s from %s to %s" % (who, u["batch"], c["name"]))
        return {"ok": True, "cohort": c["name"]}
    if str(data.get("confirm") or "") != (u["student_id"] or ""):
        raise ApiError(400, "Type the username %s to confirm." % u["student_id"])
    delete_student(con, uid)
    log_activity(con, admin["id"], "student_deleted", who)
    return {"ok": True}


# ---------- mentors ----------

@router.post("/mentors")
def mentor_add(data: dict = Body, admin: dict = Admin, con: Connection = Con):
    try:
        row = add_user(con, data.get("name"), data.get("email"), role="mentor")
    except ValueError as e:
        raise ApiError(400, str(e))
    log_activity(con, admin["id"], "mentor_added", "%s <%s>" % (row[0], row[1]))
    return JSONResponse({"name": row[0], "email": row[1], "password": row[3]}, status_code=201)


@router.post("/mentors/{mid}/{action}")
def mentor_action(mid: int, action: str, data: dict = Body, admin: dict = Admin, con: Connection = Con):
    if action not in ("password", "active"):
        raise not_found()
    u = one(con, "SELECT * FROM users WHERE id = :id AND role = 'mentor'", id=mid)
    if not u:
        raise ApiError(404, "That mentor doesn't exist.")
    if action == "password":
        row = reset_login(con, u)
        log_activity(con, admin["id"], "mentor_password_reset", u["name"])
        return {"name": u["name"], "email": u["email"], "password": row[3]}
    on = 1 if data.get("active") else 0
    run(con, "UPDATE users SET active = :a WHERE id = :id", a=on, id=mid)
    if not on:
        run(con, "DELETE FROM sessions WHERE user_id = :id", id=mid)
    log_activity(con, admin["id"], "mentor_reactivated" if on else "mentor_deactivated", u["name"])
    return {"ok": True, "active": bool(on)}


@router.post("/password")
def change_password(data: dict = Body, admin: dict = Admin, con: Connection = Con):
    if not check_login_id(str(data.get("current") or ""), admin["login_hash"]):
        raise ApiError(400, "Your current password isn't right.")
    new = str(data.get("new") or "")
    if len(new) < 8:
        raise ApiError(400, "Use at least 8 characters for the new password.")
    run(con, "UPDATE users SET login_hash = :h WHERE id = :id", h=hash_password(new), id=admin["id"])
    log_activity(con, admin["id"], "admin_password_changed")
    return {"ok": True}


# ---------- downloads ----------

@router.get("/export/{kind}.csv")
def export(kind: str, cohort: str = "", admin: dict = Admin, con: Connection = Con):
    cohort = cohort.strip()[:120]
    rows = []
    if kind == "students":
        header = ["Cohort", "Name", "Username", "Email", "Active", "Assignments open", "Submitted", "Graded", "Waiting for review",
                  "Changes requested", "Completion %", "Average %", "Grade", "Times left page", "Paste attempts", "Locked days",
                  "Last login", "Last submission", "Added"]
        for s in stats.student_rows(con, cohort or None):
            rows.append([s["cohort"], s["name"], s["username"], s["email"], "yes" if s["active"] else "no", s["assigned"], s["submitted"],
                         s["graded"], s["to_review"], s["returned"], s["completion"], s["average"], s["grade"], s["leaves"], s["pastes"],
                         s["locked"], s["last_login_at"], s["last_submitted"], s["created_at"]])
    elif kind == "mentors":
        header = ["Name", "Email", "Active", "Days uploaded", "Days edited", "Graded", "Sent back", "Graded last 7 days",
                  "Average hours to grade", "Unlocks", "Students added", "Logins", "Last login", "Added"]
        for m in stats.mentor_rows(con):
            rows.append([m["name"], m["email"], "yes" if m["active"] else "no", m["days_created"], m["days_updated"], m["graded"],
                         m["returned"], m["graded_7d"], m["avg_hours"], m["unlocks"], m["students_added"], m["logins"],
                         m["last_login_at"], m["created_at"]])
    elif kind == "cohorts":
        header = ["Cohort", "Code", "Active students", "Inactive students", "Assignments open", "Own assignments", "Submitted",
                  "Graded", "Waiting for review", "Completion %", "Average %", "Locked days", "Times students left page", "Created"]
        for c in stats.cohort_rows(con):
            rows.append([c["name"], c["code"], c["students"], c["inactive"], c["assigned"], c["own_assignments"], c["submitted"],
                         c["graded"], c["to_review"], c["completion"], c["average"], c["locked"], c["leaves"], c["created_at"]])
    elif kind == "assignments":
        header = ["Cohort", "Day", "Title", "Status", "Opens", "Due", "Questions", "Marks", "Bonus", "Strict", "Submitted", "Graded",
                  "Waiting for review", "Average %", "Created by", "Created", "Last edited by", "Last edited"]
        for a in stats.assignment_rows(con):
            if cohort and a["cohort"] not in (None, cohort):
                continue
            rows.append([a["cohort"] or "All cohorts", a["day"], a["title"], a["state"], a["publish_at"], a["due_at"], a["questions"],
                         a["total"], a["bonus"], "yes" if a["strict"] else "no", a["submitted"], a["graded"], a["to_review"],
                         a["average"], a["created_by"], a["created_at"], a["updated_by"], a["updated_at"]])
    elif kind == "activity":
        header = ["When", "Who", "Role", "What", "Details"]
        for a in stats.activity_rows(con, limit=20000):
            rows.append([a["at"], a["who"], a["role"], a["text"], a["detail"]])
    else:
        raise not_found()
    name = "vybelab-%s%s-%s.csv" % (kind, "-" + re.sub(r"[^A-Za-z0-9]+", "-", cohort).strip("-").lower() if cohort else "", stamp())
    return csv_response(header, rows, name)
