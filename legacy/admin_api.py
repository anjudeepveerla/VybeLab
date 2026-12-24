"""Admin panel API: cohorts, students, mentors, assignments, activity and downloadable insights.

Every route here needs an admin session. server.py hands /api/admin/* requests to handle().
"""
import csv
import io
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import db
from db import ApiError

LATEST = ("s.version = (SELECT MAX(version) FROM submissions "
          "WHERE user_id = s.user_id AND assignment_id = s.assignment_id)")
MAX_IMPORT_ROWS = 2000


def handle(h, con, method, path):
    admin = h.current_user(con, role="admin")
    q = parse_qs(urlparse(h.path).query)
    arg = lambda k: (q.get(k) or [""])[0].strip()[:120]
    m = lambda pattern: re.fullmatch(pattern, path)
    if method == "GET":
        if path == "/api/admin/overview":
            out = overview(con)
            out["first_password"] = db.check_login_id(db.ADMIN_FIRST_PASSWORD, admin["login_hash"])
            return h.send_json(200, out)
        if path == "/api/admin/cohorts":
            return h.send_json(200, {"cohorts": cohort_rows(con)})
        if r := m(r"/api/admin/cohorts/(\d+)"):
            return h.send_json(200, cohort_detail(con, int(r.group(1))))
        if path == "/api/admin/students":
            return h.send_json(200, {"students": student_rows(con, arg("cohort") or None), "cohorts": cohort_names(con)})
        if path == "/api/admin/mentors":
            return h.send_json(200, {"mentors": mentor_rows(con)})
        if r := m(r"/api/admin/mentors/(\d+)"):
            return h.send_json(200, mentor_detail(con, int(r.group(1))))
        if path == "/api/admin/assignments":
            return h.send_json(200, {"assignments": assignment_rows(con), "cohorts": cohort_names(con)})
        if path == "/api/admin/activity":
            return h.send_json(200, {"activity": activity_rows(con, limit=300, kind=arg("kind"))})
        if r := m(r"/api/admin/export/([a-z]+)\.csv"):
            return export(h, con, r.group(1), arg("cohort"))
    elif method == "POST":
        data = h.read_json()
        if path == "/api/admin/cohorts":
            return create_cohort(h, con, admin, data)
        if r := m(r"/api/admin/cohorts/(\d+)/(rename|delete|import|students)"):
            cohort = get_cohort_by_id(con, int(r.group(1)))
            return {"rename": rename_cohort, "delete": delete_cohort, "import": import_students,
                    "students": add_student}[r.group(2)](h, con, admin, cohort, data)
        if r := m(r"/api/admin/students/(\d+)/(password|active|delete|move)"):
            return student_action(h, con, admin, int(r.group(1)), r.group(2), data)
        if path == "/api/admin/mentors":
            return add_mentor(h, con, admin, data)
        if r := m(r"/api/admin/mentors/(\d+)/(password|active)"):
            return mentor_action(h, con, admin, int(r.group(1)), r.group(2), data)
        if path == "/api/admin/password":
            return change_own_password(h, con, admin, data)
    raise ApiError(404, "Not found.")


# ---------- helpers ----------

def now():
    return datetime.now(timezone.utc)


def pct(a, b):
    return round(a / b * 100, 1) if b else None


def cohort_names(con):
    return [r["name"] for r in con.execute("SELECT name FROM cohorts ORDER BY created_at, name")]


def get_cohort_by_id(con, cid):
    c = con.execute("SELECT * FROM cohorts WHERE id = ?", (cid,)).fetchone()
    if not c:
        raise ApiError(404, "That cohort doesn't exist. It may have been deleted.")
    return c


def assigned_ids(con, cohort):
    """Assignments a cohort's students can see now."""
    return [r["id"] for r in con.execute(
        """SELECT id FROM assignments WHERE published = 1 AND (publish_at IS NULL OR publish_at <= ?)
           AND (cohort IS NULL OR cohort = ?)""", (db.now_iso(), cohort or ""))]


def user_names(con):
    return {r["id"]: (r["name"], r["role"]) for r in con.execute("SELECT id, name, role FROM users")}


# ---------- students ----------

def student_rows(con, cohort=None):
    subs = {}
    for r in con.execute("""SELECT s.user_id, s.assignment_id, s.status, s.score, s.submitted_at, a.total
                            FROM submissions s JOIN assignments a ON a.id = s.assignment_id WHERE """ + LATEST):
        subs.setdefault(r["user_id"], []).append(r)
    integ = {}
    for r in con.execute("SELECT user_id, SUM(leaves) l, SUM(pastes) p, SUM(locked_at IS NOT NULL) k FROM integrity GROUP BY user_id"):
        integ[r["user_id"]] = r
    assigned = {}
    out = []
    for u in con.execute("""SELECT * FROM users WHERE role = 'student' AND (? IS NULL OR batch = ?)
                            ORDER BY batch, name""", (cohort, cohort)):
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
            "average": avg, "grade": db.grade_letter(avg) if avg is not None else None,
            "completion": pct(len(mine), assigned[u["batch"]]),
            "last_submitted": max((s["submitted_at"] for s in mine), default=None),
            "leaves": (i["l"] or 0) if i else 0, "pastes": (i["p"] or 0) if i else 0, "locked": (i["k"] or 0) if i else 0,
        })
    return out


def add_student(h, con, admin, cohort, data):
    try:
        row = db.add_user(con, data.get("name"), data.get("email"), cohort["name"], role="student",
                          student_id=data.get("username"), password=data.get("password"))
    except ValueError as e:
        raise ApiError(400, str(e))
    db.log_activity(con, admin["id"], "student_added", "%s (%s) in %s" % (row[0], row[5], cohort["name"]))
    con.commit()
    h.send_json(201, {"name": row[0], "email": row[1], "username": row[5], "password": row[3], "cohort": cohort["name"]})


HEADER_ALIASES = {
    "name": ("name", "full name", "fullname", "student name", "student"),
    "email": ("email", "e-mail", "mail", "email address", "email id"),
    "username": ("username", "user name", "user", "login", "login id", "student id", "id", "userid", "user id"),
    "password": ("password", "pass", "pwd", "passcode"),
}


def parse_csv(text):
    """Rows of {name, email, username, password} from a CSV. A header row is optional (then: name, email, username, password)."""
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        raise ApiError(400, "That file has no rows.")
    head = [c.strip().lower() for c in rows[0]]
    cols = {}
    for key, names in HEADER_ALIASES.items():
        for i, c in enumerate(head):
            if c in names and key not in cols:
                cols[key] = i
    if "name" in cols:
        body, first_line = rows[1:], 2
    else:
        cols, body, first_line = {"name": 0, "email": 1, "username": 2, "password": 3}, rows, 1
    if len(body) > MAX_IMPORT_ROWS:
        raise ApiError(400, "That file has %d rows. Upload at most %d at a time." % (len(body), MAX_IMPORT_ROWS))
    get = lambda r, k: r[cols[k]].strip() if k in cols and cols[k] < len(r) else ""
    return [(first_line + i, {k: get(r, k) for k in ("name", "email", "username", "password")}) for i, r in enumerate(body)]


def import_students(h, con, admin, cohort, data):
    text = str(data.get("csv") or "")
    if len(text) > 2_000_000:
        raise ApiError(413, "That file is too large. Keep it under 2 MB.")
    created, problems = [], []
    for line, r in parse_csv(text):
        try:
            row = db.add_user(con, r["name"], r["email"], cohort["name"], role="student",
                              student_id=r["username"], password=r["password"])
            created.append({"line": line, "name": row[0], "email": row[1], "username": row[5], "password": row[3],
                            "made_password": not r["password"], "made_username": not r["username"]})
        except ValueError as e:
            problems.append({"line": line, "name": r["name"], "error": str(e)})
    if created:
        db.log_activity(con, admin["id"], "students_imported", "%d students into %s" % (len(created), cohort["name"]))
    con.commit()
    h.send_json(200, {"cohort": cohort["name"], "created": created, "problems": problems})


def student_action(h, con, admin, uid, action, data):
    u = con.execute("SELECT * FROM users WHERE id = ? AND role = 'student'", (uid,)).fetchone()
    if not u:
        raise ApiError(404, "That student doesn't exist.")
    who = "%s (%s)" % (u["name"], u["student_id"])
    if action == "password":
        try:
            row = db.reset_login(con, u, data.get("password"))
        except ValueError as e:
            raise ApiError(400, str(e))
        db.log_activity(con, admin["id"], "password_reset", who)
        con.commit()
        return h.send_json(200, {"name": u["name"], "username": u["student_id"], "password": row[3]})
    if action == "active":
        on = 1 if data.get("active") else 0
        con.execute("UPDATE users SET active = ? WHERE id = ?", (on, uid))
        if not on:
            con.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
        db.log_activity(con, admin["id"], "student_reactivated" if on else "student_deactivated", who)
        con.commit()
        return h.send_json(200, {"ok": True, "active": bool(on)})
    if action == "move":
        c = db.get_cohort(con, data.get("cohort"))
        if not c:
            raise ApiError(400, "Choose a cohort to move them to.")
        con.execute("UPDATE users SET batch = ? WHERE id = ?", (c["name"], uid))
        db.log_activity(con, admin["id"], "student_moved", "%s from %s to %s" % (who, u["batch"], c["name"]))
        con.commit()
        return h.send_json(200, {"ok": True, "cohort": c["name"]})
    if action == "delete":
        if str(data.get("confirm") or "") != (u["student_id"] or ""):
            raise ApiError(400, "Type the username %s to confirm." % u["student_id"])
        paths = db.delete_student(con, uid)
        db.log_activity(con, admin["id"], "student_deleted", who)
        con.commit()
        db.remove_files(paths)
        return h.send_json(200, {"ok": True})


# ---------- cohorts ----------

def cohort_rows(con):
    students = student_rows(con)
    out = []
    for c in con.execute("SELECT * FROM cohorts ORDER BY created_at, name"):
        mine = [s for s in students if s["cohort"] == c["name"]]
        act = [s for s in mine if s["active"]]
        assigned = len(assigned_ids(con, c["name"]))
        submitted = sum(s["submitted"] for s in act)
        graded = sum(s["graded"] for s in act)
        avgs = [s["average"] for s in act if s["average"] is not None]
        out.append({
            "id": c["id"], "name": c["name"], "code": c["code"], "created_at": c["created_at"],
            "students": len(act), "inactive": len(mine) - len(act), "assigned": assigned,
            "own_assignments": con.execute("SELECT COUNT(*) FROM assignments WHERE cohort = ?", (c["name"],)).fetchone()[0],
            "submitted": submitted, "graded": graded, "to_review": sum(s["to_review"] for s in act),
            "completion": pct(submitted, assigned * len(act)), "average": round(sum(avgs) / len(avgs), 1) if avgs else None,
            "locked": sum(s["locked"] for s in act), "leaves": sum(s["leaves"] for s in act),
        })
    return out


def cohort_detail(con, cid):
    c = get_cohort_by_id(con, cid)
    summary = next(r for r in cohort_rows(con) if r["id"] == cid)
    students = student_rows(con, c["name"])
    assignments = [a for a in assignment_rows(con) if a["cohort"] in (None, c["name"])]
    for a in assignments:   # this cohort's numbers only
        rows = con.execute("""SELECT s.status, s.score FROM submissions s JOIN users u ON u.id = s.user_id
                              WHERE s.assignment_id = ? AND u.batch = ? AND u.active = 1 AND """ + LATEST, (a["id"], c["name"])).fetchall()
        sc = [r["score"] for r in rows if r["status"] == "graded" and r["score"] is not None]
        a.update(submitted=len(rows), graded=len(sc), to_review=sum(1 for r in rows if r["status"] == "submitted"),
                 average=pct(sum(min(s, a["total"]) for s in sc) / len(sc), a["total"]) if sc else None,
                 students=summary["students"])
    return {"cohort": summary, "students": students, "assignments": assignments, "cohorts": cohort_names(con)}


def create_cohort(h, con, admin, data):
    try:
        c = db.add_cohort(con, data.get("name"), data.get("code"))
    except ValueError as e:
        raise ApiError(400, str(e))
    db.log_activity(con, admin["id"], "cohort_created", "%s (%s)" % (c["name"], c["code"]))
    con.commit()
    h.send_json(201, {"id": c["id"], "name": c["name"], "code": c["code"]})


def rename_cohort(h, con, admin, cohort, data):
    name = " ".join(str(data.get("name") or "").split())[:40]
    if not name:
        raise ApiError(400, "Give the cohort a name.")
    clash = con.execute("SELECT 1 FROM cohorts WHERE name = ? COLLATE NOCASE AND id != ?", (name, cohort["id"])).fetchone()
    if clash:
        raise ApiError(400, "There is already a cohort called %s." % name)
    con.execute("UPDATE cohorts SET name = ? WHERE id = ?", (name, cohort["id"]))
    con.execute("UPDATE users SET batch = ? WHERE batch = ?", (name, cohort["name"]))
    con.execute("UPDATE assignments SET cohort = ? WHERE cohort = ?", (name, cohort["name"]))
    db.log_activity(con, admin["id"], "cohort_renamed", "%s to %s" % (cohort["name"], name))
    con.commit()
    h.send_json(200, {"id": cohort["id"], "name": name})


def backup_db(con, label):
    folder = db.DATA / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ("before-%s-%s.db" % (label, datetime.now().strftime("%Y%m%d-%H%M%S")))
    dest = sqlite3.connect(target)
    con.backup(dest)
    dest.close()
    return target.name


def delete_cohort(h, con, admin, cohort, data):
    if str(data.get("confirm") or "").strip().lower() != cohort["name"].lower():
        raise ApiError(400, "Type the cohort's name, %s, to confirm." % cohort["name"])
    con.commit()
    backup = backup_db(con, "deleting-" + re.sub(r"[^A-Za-z0-9]+", "-", cohort["name"]).strip("-").lower())
    paths = []
    users = [r["id"] for r in con.execute("SELECT id FROM users WHERE role = 'student' AND batch = ?", (cohort["name"],))]
    for uid in users:
        paths += db.delete_student(con, uid)
    own = [r["id"] for r in con.execute("SELECT id FROM assignments WHERE cohort = ?", (cohort["name"],))]
    sheets = [r[0] for r in con.execute("SELECT worksheet FROM assignments WHERE cohort = ? AND worksheet IS NOT NULL", (cohort["name"],))]
    for aid in own:
        paths += [r[0] for r in con.execute("SELECT stored_path FROM submissions WHERE assignment_id = ?", (aid,))]
        for table in ("submissions", "drafts", "integrity"):
            con.execute("DELETE FROM %s WHERE assignment_id = ?" % table, (aid,))
        con.execute("DELETE FROM assignments WHERE id = ?", (aid,))
    con.execute("DELETE FROM cohorts WHERE id = ?", (cohort["id"],))
    db.log_activity(con, admin["id"], "cohort_deleted", "%s: %d students, %d assignments (backup %s)" % (cohort["name"], len(users), len(own), backup))
    con.commit()
    db.remove_files(paths)
    for name in sheets:   # the day sheets students downloaded for those assignments
        f = (db.ROOT / "static" / "worksheets" / name)
        if f.parent.name == "worksheets" and f.is_file() and "/" not in name:
            f.unlink()
    h.send_json(200, {"ok": True, "students": len(users), "assignments": len(own), "backup": backup})


# ---------- mentors ----------

def mentor_rows(con):
    week = (now() - timedelta(days=7)).replace(microsecond=0).isoformat()
    out = []
    for u in con.execute("SELECT * FROM users WHERE role = 'mentor' ORDER BY active DESC, name"):
        graded = con.execute("""SELECT submitted_at, graded_at FROM submissions WHERE graded_by = ? AND status = 'graded'""",
                             (u["id"],)).fetchall()
        waits = []
        for r in graded:
            a, b = db.parse_iso(r["submitted_at"]), db.parse_iso(r["graded_at"])
            if a and b and b >= a:
                waits.append((b - a).total_seconds() / 3600)
        acts = {r["kind"]: r["n"] for r in con.execute("SELECT kind, COUNT(*) n FROM activity WHERE user_id = ? GROUP BY kind", (u["id"],))}
        out.append({
            "id": u["id"], "name": u["name"], "email": u["email"], "active": bool(u["active"]),
            "created_at": u["created_at"], "last_login_at": u["last_login_at"],
            "days_created": con.execute("SELECT COUNT(*) FROM assignments WHERE created_by = ?", (u["id"],)).fetchone()[0],
            "days_updated": acts.get("assignment_updated", 0),
            "graded": len(graded),
            "returned": con.execute("SELECT COUNT(*) FROM submissions WHERE graded_by = ? AND status = 'returned'", (u["id"],)).fetchone()[0],
            "graded_7d": sum(1 for r in graded if (r["graded_at"] or "") >= week),
            "avg_hours": round(sum(waits) / len(waits), 1) if waits else None,
            "unlocks": acts.get("unlocked", 0), "students_added": acts.get("student_added", 0),
            "logins": acts.get("login", 0),
        })
    return out


def mentor_detail(con, mid):
    u = con.execute("SELECT * FROM users WHERE id = ? AND role = 'mentor'", (mid,)).fetchone()
    if not u:
        raise ApiError(404, "That mentor doesn't exist.")
    summary = next(r for r in mentor_rows(con) if r["id"] == mid)
    per_day = [dict(r) for r in con.execute(
        """SELECT a.id, a.day, a.title, a.cohort, COUNT(s.id) n, AVG(CASE WHEN s.status = 'graded' THEN s.score * 100.0 / a.total END) avg
           FROM submissions s JOIN assignments a ON a.id = s.assignment_id
           WHERE s.graded_by = ? GROUP BY a.id ORDER BY a.day""", (mid,))]
    created = [dict(r) for r in con.execute("SELECT id, day, title, cohort, created_at, published, publish_at FROM assignments WHERE created_by = ? ORDER BY day", (mid,))]
    daily = daily_counts(con, "SELECT graded_at FROM submissions WHERE graded_by = ? AND graded_at IS NOT NULL", (mid,))
    return {"mentor": summary, "per_assignment": per_day, "created": created, "daily": daily,
            "activity": activity_rows(con, limit=200, user_id=mid)}


def add_mentor(h, con, admin, data):
    try:
        row = db.add_user(con, data.get("name"), data.get("email"), role="mentor")
    except ValueError as e:
        raise ApiError(400, str(e))
    db.log_activity(con, admin["id"], "mentor_added", "%s <%s>" % (row[0], row[1]))
    con.commit()
    h.send_json(201, {"name": row[0], "email": row[1], "password": row[3]})


def mentor_action(h, con, admin, mid, action, data):
    u = con.execute("SELECT * FROM users WHERE id = ? AND role = 'mentor'", (mid,)).fetchone()
    if not u:
        raise ApiError(404, "That mentor doesn't exist.")
    if action == "password":
        row = db.reset_login(con, u)
        db.log_activity(con, admin["id"], "mentor_password_reset", u["name"])
        con.commit()
        return h.send_json(200, {"name": u["name"], "email": u["email"], "password": row[3]})
    on = 1 if data.get("active") else 0
    con.execute("UPDATE users SET active = ? WHERE id = ?", (on, mid))
    if not on:
        con.execute("DELETE FROM sessions WHERE user_id = ?", (mid,))
    db.log_activity(con, admin["id"], "mentor_reactivated" if on else "mentor_deactivated", u["name"])
    con.commit()
    h.send_json(200, {"ok": True, "active": bool(on)})


def change_own_password(h, con, admin, data):
    if not db.check_login_id(str(data.get("current") or ""), admin["login_hash"]):
        raise ApiError(400, "Your current password isn't right.")
    new = str(data.get("new") or "")
    if len(new) < 8:
        raise ApiError(400, "Use at least 8 characters for the new password.")
    con.execute("UPDATE users SET login_hash = ? WHERE id = ?", (db.hash_password(new), admin["id"]))
    db.log_activity(con, admin["id"], "admin_password_changed")
    con.commit()
    h.send_json(200, {"ok": True})


# ---------- assignments ----------

def assignment_rows(con):
    names = user_names(con)
    nowi = db.now_iso()
    out = []
    for a in con.execute("SELECT * FROM assignments ORDER BY COALESCE(cohort, ''), day, id"):
        rows = con.execute("SELECT s.status, s.score FROM submissions s WHERE s.assignment_id = ? AND " + LATEST, (a["id"],)).fetchall()
        sc = [r["score"] for r in rows if r["status"] == "graded" and r["score"] is not None]
        spec = json.loads(a["spec"])
        state = "draft" if not a["published"] else "scheduled" if a["publish_at"] and a["publish_at"] > nowi else "open"
        out.append({
            "id": a["id"], "day": a["day"], "title": a["title"], "cohort": a["cohort"], "total": a["total"], "bonus": a["bonus"],
            "questions": len(spec.get("questions", [])), "strict": bool(spec.get("strict", True)), "due_at": a["due_at"],
            "publish_at": a["publish_at"], "state": state, "worksheet": bool(a["worksheet"]),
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


def activity_rows(con, limit=50, user_id=None, kind=""):
    names = user_names(con)
    sql = "SELECT * FROM activity WHERE 1 = 1"
    params = []
    if user_id:
        sql += " AND user_id = ?"
        params.append(user_id)
    if kind:
        sql += " AND kind = ?"
        params.append(kind)
    elif not user_id:
        sql += " AND NOT (kind = 'login' AND user_id NOT IN (SELECT id FROM users WHERE role IN ('mentor', 'admin')))"   # skip student logins
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    out = []
    for r in con.execute(sql, params):
        name, role = names.get(r["user_id"], ("Someone (removed)", ""))
        out.append({"at": r["at"], "who": name, "role": role, "kind": r["kind"],
                    "text": KIND_TEXT.get(r["kind"], r["kind"].replace("_", " ")), "detail": r["detail"]})
    return out


def daily_counts(con, sql, params=(), days=30):
    """Counts per local day for the last `days` days, oldest first."""
    today = datetime.now().astimezone().date()
    keys = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    counts = dict.fromkeys(keys, 0)
    for (iso,) in con.execute(sql, params):
        d = db.parse_iso(iso)
        if d:
            k = d.astimezone().date().isoformat()
            if k in counts:
                counts[k] += 1
    return [{"day": k, "n": counts[k]} for k in keys]


def overview(con):
    students = student_rows(con)
    act = [s for s in students if s["active"]]
    graded_rows = con.execute("""SELECT s.score, a.total, s.grade FROM submissions s JOIN assignments a ON a.id = s.assignment_id
                                 WHERE s.status = 'graded' AND s.score IS NOT NULL AND """ + LATEST).fetchall()
    grades = {}
    for r in graded_rows:
        g = (r["grade"] or "").replace(db.MINUS, "-")
        grades[g] = grades.get(g, 0) + 1
    avg = round(sum(min(r["score"], r["total"]) / r["total"] for r in graded_rows if r["total"]) / len(graded_rows) * 100, 1) if graded_rows else None
    status = {r["status"]: r["n"] for r in con.execute("SELECT s.status, COUNT(*) n FROM submissions s WHERE " + LATEST + " GROUP BY s.status")}
    integ = con.execute("SELECT COALESCE(SUM(leaves),0) l, COALESCE(SUM(pastes),0) p, COALESCE(SUM(locked_at IS NOT NULL),0) k FROM integrity").fetchone()
    mentors = mentor_rows(con)
    week = (now() - timedelta(days=7)).replace(microsecond=0).isoformat()
    return {
        "kpis": {
            "cohorts": con.execute("SELECT COUNT(*) FROM cohorts").fetchone()[0],
            "students": len(act), "inactive_students": len(students) - len(act),
            "mentors": sum(1 for m in mentors if m["active"]),
            "assignments": con.execute("SELECT COUNT(*) FROM assignments WHERE published = 1").fetchone()[0],
            "scheduled": con.execute("SELECT COUNT(*) FROM assignments WHERE published = 1 AND publish_at > ?", (db.now_iso(),)).fetchone()[0],
            "submissions": sum(status.values()), "to_review": status.get("submitted", 0), "graded": status.get("graded", 0),
            "returned": status.get("returned", 0), "average": avg,
            "active_7d": sum(1 for s in act if (s["last_login_at"] or "") >= week),
            "leaves": integ["l"], "pastes": integ["p"], "locked": integ["k"],
        },
        "daily": {
            "submitted": daily_counts(con, "SELECT s.submitted_at FROM submissions s WHERE " + LATEST),
            "graded": daily_counts(con, "SELECT graded_at FROM submissions WHERE status = 'graded' AND graded_at IS NOT NULL"),
        },
        "grades": [{"grade": g, "n": grades.get(g, 0)} for g in ("A+", "A", "A-", "B", "C", "D", "F")],
        "cohorts": cohort_rows(con),
        "mentors": mentors,
        "top": sorted([s for s in act if s["average"] is not None], key=lambda s: (-s["average"], -s["graded"]))[:5],
        "attention": sorted([s for s in act if s["locked"] or (s["assigned"] and (s["completion"] or 0) < 50)],
                            key=lambda s: (-s["locked"], s["completion"] or 0))[:8],
        "activity": activity_rows(con, limit=20),
    }


# ---------- downloads ----------

def csv_cell(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def export(h, con, kind, cohort):
    buf = io.StringIO()
    w = csv.writer(buf)
    rows = []
    if kind == "students":
        w.writerow(["Cohort", "Name", "Username", "Email", "Active", "Assignments open", "Submitted", "Graded", "Waiting for review",
                    "Changes requested", "Completion %", "Average %", "Grade", "Times left page", "Paste attempts", "Locked days",
                    "Last login", "Last submission", "Added"])
        for s in student_rows(con, cohort or None):
            rows.append([s["cohort"], s["name"], s["username"], s["email"], "yes" if s["active"] else "no", s["assigned"], s["submitted"],
                         s["graded"], s["to_review"], s["returned"], s["completion"], s["average"], s["grade"], s["leaves"], s["pastes"],
                         s["locked"], s["last_login_at"], s["last_submitted"], s["created_at"]])
    elif kind == "mentors":
        w.writerow(["Name", "Email", "Active", "Days uploaded", "Days edited", "Graded", "Sent back", "Graded last 7 days",
                    "Average hours to grade", "Unlocks", "Students added", "Logins", "Last login", "Added"])
        for m in mentor_rows(con):
            rows.append([m["name"], m["email"], "yes" if m["active"] else "no", m["days_created"], m["days_updated"], m["graded"],
                         m["returned"], m["graded_7d"], m["avg_hours"], m["unlocks"], m["students_added"], m["logins"],
                         m["last_login_at"], m["created_at"]])
    elif kind == "cohorts":
        w.writerow(["Cohort", "Code", "Active students", "Inactive students", "Assignments open", "Own assignments", "Submitted",
                    "Graded", "Waiting for review", "Completion %", "Average %", "Locked days", "Times students left page", "Created"])
        for c in cohort_rows(con):
            rows.append([c["name"], c["code"], c["students"], c["inactive"], c["assigned"], c["own_assignments"], c["submitted"],
                         c["graded"], c["to_review"], c["completion"], c["average"], c["locked"], c["leaves"], c["created_at"]])
    elif kind == "assignments":
        w.writerow(["Cohort", "Day", "Title", "Status", "Opens", "Due", "Questions", "Marks", "Bonus", "Strict", "Submitted", "Graded",
                    "Waiting for review", "Average %", "Created by", "Created", "Last edited by", "Last edited"])
        for a in assignment_rows(con):
            if cohort and a["cohort"] not in (None, cohort):
                continue
            rows.append([a["cohort"] or "All cohorts", a["day"], a["title"], a["state"], a["publish_at"], a["due_at"], a["questions"],
                         a["total"], a["bonus"], "yes" if a["strict"] else "no", a["submitted"], a["graded"], a["to_review"],
                         a["average"], a["created_by"], a["created_at"], a["updated_by"], a["updated_at"]])
    elif kind == "activity":
        w.writerow(["When", "Who", "Role", "What", "Details"])
        for a in activity_rows(con, limit=20000):
            rows.append([a["at"], a["who"], a["role"], a["text"], a["detail"]])
    else:
        raise ApiError(404, "Not found.")
    for r in rows:
        w.writerow([csv_cell(v) for v in r])
    stamp = datetime.now().strftime("%Y-%m-%d")
    name = "vybelab-%s%s-%s.csv" % (kind, "-" + re.sub(r"[^A-Za-z0-9]+", "-", cohort).strip("-").lower() if cohort else "", stamp)
    h.send_bytes(200, buf.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8",
                 {"Content-Disposition": 'attachment; filename="%s"' % name, "Cache-Control": "no-store"})
