"""Mentor dashboard API. Mentors and the admin can use it; students can't."""
import base64
import binascii
import re
from datetime import timezone

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Connection

from .. import auth
from ..db import all_, dumps, get_con, insert, log_activity, now_iso, one, run, upsert
from ..errors import ApiError, bad_request
from ..services import grading, sheet_reader, stats
from ..services.assignments import (assigned_ids, batches, get_assignment, integrity_row, integrity_state, is_strict,
                                    public_submission, spec_of)
from ..services.csv_io import csv_response, stamp
from ..services.grading import num, tidy
from ..services.notebook import notebook_for_review, warnings_of
from ..services.users import add_user, first_name, get_cohort, reset_login
from . import admin as admin_routes
from .student import MAX_UPLOAD, submission_file

router = APIRouter(prefix="/api/mentor")
Mentor = Depends(auth.mentor_user)
Con = Depends(get_con)
Body = Depends(auth.json_body)
WORKSHEET_TYPES = {".docx", ".pdf", ".ipynb", ".txt", ".md"}
GONE = "This submission was replaced by a newer one, or it doesn't exist. Open the review queue to see the latest."


def arg(v: str) -> str:
    return (v or "").strip()[:120]


def clean(value, limit):
    return " ".join(str(value or "").split())[:limit]


# ---------- overview ----------

@router.get("/overview")
def overview(cohort: str = "", user: dict = Mentor, con: Connection = Con):
    cohort = arg(cohort)
    students = int(one(con, """SELECT COUNT(*) AS n FROM users WHERE role = 'student' AND active = 1
                               AND (:c = '' OR batch = :c)""", c=cohort)["n"])
    per: dict = {}
    for r in all_(con, """SELECT s.assignment_id, s.status, s.score FROM submissions s JOIN users u ON u.id = s.user_id
                          WHERE u.role = 'student' AND u.active = 1 AND (:c = '' OR u.batch = :c)""", c=cohort):
        d = per.setdefault(r["assignment_id"], {"submitted": 0, "to_review": 0, "graded": 0, "returned": 0, "scores": []})
        d["submitted"] += 1
        d[{"graded": "graded", "returned": "returned"}.get(r["status"], "to_review")] += 1
        if r["status"] == "graded" and r["score"] is not None:
            d["scores"].append(r["score"])
    out = []
    nowi = now_iso()
    for a in all_(con, "SELECT * FROM assignments WHERE :c = '' OR cohort IS NULL OR cohort = :c ORDER BY day, id", c=cohort):
        d = per.get(a["id"], {"submitted": 0, "to_review": 0, "graded": 0, "returned": 0, "scores": []})
        avg = round(sum(d["scores"]) / len(d["scores"]) / a["total"] * 100, 1) if d["scores"] and a["total"] else None
        out.append({"id": a["id"], "day": a["day"], "title": a["title"], "total": tidy(a["total"]), "bonus": tidy(a["bonus"]),
                    "published": bool(a["published"]) and not (a["publish_at"] and a["publish_at"] > nowi),
                    "publish_at": a["publish_at"], "cohort": a["cohort"], "due_at": a["due_at"], "students": students,
                    "submitted": d["submitted"], "to_review": d["to_review"], "graded": d["graded"],
                    "returned": d["returned"], "missing": max(0, students - d["submitted"]), "average": avg})
    locked = [{"user_id": r["user_id"], "assignment_id": r["assignment_id"], "name": r["name"], "email": r["email"],
               "batch": r["batch"], "day": r["day"], "title": r["title"], "leaves": r["leaves"], "pastes": r["pastes"],
               "locked_at": r["locked_at"]}
              for r in all_(con, """SELECT i.*, u.name, u.email, u.batch, a.day, a.title FROM integrity i
                                    JOIN users u ON u.id = i.user_id JOIN assignments a ON a.id = i.assignment_id
                                    WHERE i.locked_at IS NOT NULL AND (:c = '' OR u.batch = :c)
                                    ORDER BY i.locked_at DESC""", c=cohort)]
    return {"students": students, "assignments": out, "batches": batches(con), "locked": locked,
            **{k: sum(x[k] for x in out) for k in ("to_review", "graded", "returned")}}


@router.get("/cohorts")
def cohorts(user: dict = Mentor, con: Connection = Con):
    return {"cohorts": [{"name": c["name"], "code": c["code"], "students": c["students"]} for c in stats.cohort_rows(con)]}


# ---------- review queue ----------

def queue_item(r: dict) -> dict:
    checks = r["checks_obj"]
    return {
        "id": r["id"], "user_id": r["user_id"], "name": r["name"], "email": r["email"], "batch": r["batch"],
        "assignment_id": r["assignment_id"], "day": r["day"], "title": r["title"], "total": tidy(r["total"]),
        "version": r["version"], "filename": r["filename"], "size": r["size"], "submitted_at": r["submitted_at"],
        "status": r["status"], "score": tidy(r["score"]), "grade": r["grade"], "graded_at": r["graded_at"],
        "late": bool(checks.get("late")), "warnings": warnings_of(checks), "has_note": bool(r["note"]),
        "editor": checks.get("source") == "editor",
        "leaves": r["leaves"] or 0, "pastes": r["pastes"] or 0, "locked": bool(r["locked_at"]),
    }


def queue(con: Connection, status="", aid="", batch="", student="", search="") -> list[dict]:
    from ..db import loads
    sql = """SELECT s.*, u.name, u.email, u.batch, a.day, a.title, a.total, i.leaves, i.pastes, i.locked_at
             FROM submissions s JOIN users u ON u.id = s.user_id JOIN assignments a ON a.id = s.assignment_id
             LEFT JOIN integrity i ON i.user_id = s.user_id AND i.assignment_id = s.assignment_id
             WHERE u.role = 'student'"""
    params: dict = {}
    if status in ("submitted", "graded", "returned"):
        sql += " AND s.status = :status"
        params["status"] = status
    if aid:
        sql += " AND s.assignment_id = :aid"
        params["aid"] = aid
    if batch:
        sql += " AND COALESCE(u.batch, '') = :batch"
        params["batch"] = batch
    if student.isdigit():
        sql += " AND u.id = :student"
        params["student"] = int(student)
    search = re.sub(r"[%_]", "", search.lower())
    if search:
        sql += " AND (LOWER(u.name) LIKE :q OR u.email LIKE :q)"
        params["q"] = "%" + search + "%"
    sql += """ ORDER BY CASE s.status WHEN 'submitted' THEN 0 WHEN 'returned' THEN 1 ELSE 2 END,
               CASE WHEN s.status = 'submitted' THEN s.submitted_at END ASC,
               COALESCE(s.graded_at, s.submitted_at) DESC, a.day, u.name"""
    rows = all_(con, sql, **params)
    for r in rows:
        r["checks_obj"] = loads(r["checks"], {}) or {}
    return [queue_item(r) for r in rows]


@router.get("/submissions")
def submissions(status: str = "", assignment: str = "", batch: str = "", student: str = "", q: str = "",
                user: dict = Mentor, con: Connection = Con):
    return {"submissions": queue(con, arg(status), arg(assignment), arg(batch), arg(student), arg(q))}


@router.get("/submissions/{sid}")
def submission(sid: int, user: dict = Mentor, con: Connection = Con):
    s = one(con, "SELECT * FROM submissions WHERE id = :id", id=sid)
    if not s:
        raise ApiError(404, GONE)
    u = one(con, "SELECT * FROM users WHERE id = :id", id=s["user_id"])
    a = get_assignment(con, s["assignment_id"])
    ids = [q["id"] for q in queue(con, status="submitted")]
    later = [i for i in ids if i != sid]
    if sid in ids:
        later = ids[ids.index(sid) + 1:] + ids[:ids.index(sid)]
    sub = public_submission(s)
    f = one(con, "SELECT content FROM submission_files WHERE submission_id = :id", id=sid)
    return {
        "submission": sub, "latest_id": s["id"], "next_id": later[0] if later else None, "queue_left": len(later),
        "student": {"id": u["id"], "name": u["name"], "email": u["email"], "batch": u["batch"]},
        "assignment": {"id": a["id"], "day": a["day"], "title": a["title"], "total": tidy(a["total"]), "bonus": tidy(a["bonus"]),
                       "due_at": a["due_at"], "questions": spec_of(a).get("questions", []),
                       "expected_filename": "%s%s.ipynb" % (a["file_prefix"] or "", first_name(u["name"]))},
        "versions": [sub],
        "notebook": notebook_for_review(bytes(f["content"]) if f else None),
        "strict": is_strict(a),
        "integrity": integrity_state(integrity_row(con, s["user_id"], s["assignment_id"])),
    }


@router.get("/submissions/{sid}/file")
def submission_download(sid: int, user: dict = Mentor, con: Connection = Con):
    return submission_file(con, one(con, "SELECT * FROM submissions WHERE id = :id", id=sid))


@router.post("/submissions/{sid}/review")
def review(sid: int, data: dict = Body, mentor: dict = Mentor, con: Connection = Con):
    s = one(con, "SELECT * FROM submissions WHERE id = :id", id=sid)
    if not s:
        raise ApiError(404, GONE)
    a = get_assignment(con, s["assignment_id"])
    questions = spec_of(a).get("questions", [])
    feedback = str(data.get("feedback") or "").strip()[:4000]
    action = data.get("action")
    if action == "return":
        if not feedback:
            raise ApiError(400, "Write what the student needs to change before you send it back.")
        run(con, """UPDATE submissions SET status = 'returned', score = NULL, grade = NULL, marks = NULL,
                    feedback = :f, graded_at = :t, graded_by = :m WHERE id = :id""",
            f=feedback, t=now_iso(), m=mentor["id"], id=sid)
        log_activity(con, mentor["id"], "returned", "Day %d · submission %d" % (a["day"], sid))
    elif action == "grade":
        given = {}
        for m in data.get("marks") or []:
            if isinstance(m, dict) and str(m.get("n", "")).isdigit():
                given[int(m["n"])] = m
        marks, total = [], 0.0
        for q in questions:
            m = given.get(int(q["n"]))
            val = num(m.get("marks")) if m else None
            if val is None:
                raise ApiError(400, "Give marks for Q%d." % q["n"])
            if not 0 <= val <= q["marks"]:
                raise ApiError(400, "Q%d marks must be between 0 and %s." % (q["n"], tidy(q["marks"])))
            bonus = num(m.get("bonus") or 0)
            if bonus is None or not 0 <= bonus <= (q.get("bonus") or 0):
                raise ApiError(400, "Q%d bonus must be between 0 and %s." % (q["n"], tidy(q.get("bonus") or 0)))
            marks.append({"n": q["n"], "marks": tidy(val), "bonus": tidy(bonus)})
            total += val + bonus
        percent = total / a["total"] * 100 if a["total"] else 0
        run(con, """UPDATE submissions SET status = 'graded', score = :s, grade = :g, marks = :mk, feedback = :f,
                    graded_at = :t, graded_by = :m WHERE id = :id""",
            s=tidy(round(total, 2)), g=grading.grade_letter(percent), mk=dumps(marks), f=feedback or None,
            t=now_iso(), m=mentor["id"], id=sid)
        log_activity(con, mentor["id"], "graded", "Day %d · submission %d · %s/%s" % (a["day"], sid, tidy(round(total, 2)), tidy(a["total"])))
    else:
        raise ApiError(400, "Choose to grade it or send it back.")
    grading.clear_cache()
    ids = [q["id"] for q in queue(con, status="submitted")]
    row = one(con, "SELECT * FROM submissions WHERE id = :id", id=sid)
    return {"submission": public_submission(row), "next_id": ids[0] if ids else None, "queue_left": len(ids)}


# ---------- students ----------

@router.get("/students")
def students(cohort: str = "", user: dict = Mentor, con: Connection = Con):
    cohort = arg(cohort)
    board = {p["user_id"]: p for p in grading.leaderboard(con, "all", cohort or None)}
    st: dict = {}
    for r in all_(con, "SELECT user_id, status, submitted_at FROM submissions"):
        d = st.setdefault(r["user_id"], {"submitted": 0, "graded": 0, "returned": 0, "to_review": 0, "last": None})
        d["submitted"] += 1
        d[{"graded": "graded", "returned": "returned"}.get(r["status"], "to_review")] += 1
        d["last"] = max(d["last"] or "", r["submitted_at"])
    opened: dict = {}
    out = []
    for u in all_(con, """SELECT * FROM users WHERE role = 'student' AND (:c = '' OR batch = :c)
                          ORDER BY active DESC, batch, name""", c=cohort):
        if u["batch"] not in opened:
            opened[u["batch"]] = len(assigned_ids(con, u["batch"]))
        d = st.get(u["id"], {"submitted": 0, "graded": 0, "returned": 0, "to_review": 0, "last": None})
        b = board.get(u["id"])
        out.append({"id": u["id"], "name": u["name"], "email": u["email"], "batch": u["batch"], "username": u["student_id"],
                    "active": bool(u["active"]), "created_at": u["created_at"], "assignments": opened[u["batch"]],
                    "submitted": d["submitted"], "graded": d["graded"], "returned": d["returned"],
                    "to_review": d["to_review"], "last_submitted": d["last"],
                    "rank": b["rank"] if b else None, "score": b["score"] if b else None, "grade": b["grade"] if b else None})
    return {"students": out, "batches": batches(con)}


@router.post("/students")
def add_student(data: dict = Body, mentor: dict = Mentor, con: Connection = Con):
    try:
        row = add_user(con, data.get("name"), data.get("email"), data.get("batch"), role="student",
                       student_id=data.get("username"), password=data.get("password"))
    except ValueError as e:
        raise ApiError(400, str(e))
    log_activity(con, mentor["id"], "student_added", "%s (%s) in %s" % (row[0], row[5], row[2]))
    return JSONResponse({"name": row[0], "email": row[1], "login_id": row[3], "username": row[5], "cohort": row[2]},
                        status_code=201)


@router.post("/students/{uid}/{action}")
def student_action(uid: int, action: str, data: dict = Body, mentor: dict = Mentor, con: Connection = Con):
    if action not in ("reset", "active"):
        raise ApiError(404, "Not found.")
    u = one(con, "SELECT * FROM users WHERE id = :id AND role = 'student'", id=uid)
    if not u:
        raise ApiError(404, "That student doesn't exist.")
    if action == "reset":
        row = reset_login(con, u)
        log_activity(con, mentor["id"], "password_reset", "%s (%s)" % (u["name"], u["student_id"]))
        return {"name": u["name"], "email": u["email"], "login_id": row[3], "username": u["student_id"]}
    active = 1 if data.get("active") else 0
    run(con, "UPDATE users SET active = :a WHERE id = :id", a=active, id=uid)
    log_activity(con, mentor["id"], "student_reactivated" if active else "student_deactivated", "%s (%s)" % (u["name"], u["student_id"]))
    if not active:
        run(con, "DELETE FROM sessions WHERE user_id = :id", id=uid)
    grading.clear_cache()
    return {"ok": True, "active": bool(active)}


@router.post("/unlock")
def unlock(data: dict = Body, mentor: dict = Mentor, con: Connection = Con):
    try:
        uid = int(data.get("user_id"))
    except (TypeError, ValueError):
        raise bad_request()
    aid = str(data.get("assignment_id") or "")
    row = integrity_row(con, uid, aid)
    if not row:
        raise ApiError(404, "Nothing to unlock.")
    from ..db import loads
    events = (loads(row["events"], []) + [{"kind": "unlock", "at": now_iso(), "detail": mentor["name"]}])[-100:]
    run(con, """UPDATE integrity SET leaves = 0, locked_at = NULL, unlocks = unlocks + 1, events = :e
                WHERE user_id = :u AND assignment_id = :a""", e=dumps(events), u=uid, a=aid)
    log_activity(con, mentor["id"], "unlocked", "student %d · %s" % (uid, aid))
    return integrity_state(integrity_row(con, uid, aid))


@router.get("/leaderboard")
def leaderboard(period: str = "", batch: str = "", user: dict = Mentor, con: Connection = Con):
    period = "week" if arg(period) == "week" else "all"
    return {"period": period, "batches": batches(con), "rows": grading.leaderboard(con, period, arg(batch) or None)}


@router.get("/grades.csv")
def grades_csv(cohort: str = "", user: dict = Mentor, con: Connection = Con):
    cohort = arg(cohort)
    assignments = [a for a in all_(con, "SELECT * FROM assignments ORDER BY day, id") if not cohort or a["cohort"] in (None, cohort)]
    latest = {(r["user_id"], r["assignment_id"]): r for r in all_(con, "SELECT * FROM submissions")}
    board = {p["user_id"]: p for p in grading.leaderboard(con, "all")}
    header = (["Student", "Email", "Batch"] + ["Day %d: %s (/%s)" % (a["day"], a["title"], tidy(a["total"])) for a in assignments]
              + ["Score %", "Grade", "Rank"])
    rows = []
    for u in all_(con, """SELECT * FROM users WHERE role = 'student' AND active = 1 AND (:c = '' OR batch = :c)
                          ORDER BY batch, name""", c=cohort):
        cells = []
        for a in assignments:
            s = latest.get((u["id"], a["id"]))
            cells.append("" if not s else tidy(s["score"]) if s["status"] == "graded" else
                         "changes requested" if s["status"] == "returned" else "to review")
        b = board.get(u["id"])
        rows.append([u["name"], u["email"] or u["student_id"], u["batch"]] + cells +
                    [b["score"] if b else "", b["grade"] if b else "", b["rank"] if b else ""])
    return csv_response(header, rows, "vybelab-grades-%s.csv" % stamp())


# ---------- cohorts (mentors can add one and import a class) ----------

@router.post("/cohorts")
def cohort_create(data: dict = Body, mentor: dict = Mentor, con: Connection = Con):
    return admin_routes.create_cohort(con, mentor, data)


@router.post("/cohorts/import")
def cohort_import(data: dict = Body, mentor: dict = Mentor, con: Connection = Con):
    c = get_cohort(con, data.get("cohort"))
    if not c:
        raise ApiError(400, "Choose the cohort to add these students to.")
    return admin_routes.import_students(con, mentor, c, data)


# ---------- assignments ----------

def assignment_out(con: Connection, aid: str) -> dict:
    a = get_assignment(con, aid)
    out = {k: a[k] for k in ("id", "day", "title", "subtitle", "due_at", "worksheet", "file_prefix",
                             "publish_at", "cohort", "created_at", "updated_at")}
    out["total"], out["bonus"] = tidy(a["total"]), tidy(a["bonus"])
    who = {r["id"]: r["name"] for r in all_(con, "SELECT id, name FROM users WHERE id IN (:a, :b)",
                                            a=a["created_by"] or 0, b=a["updated_by"] or 0)}
    out["created_by"], out["updated_by"] = who.get(a["created_by"]), who.get(a["updated_by"])
    out.update(spec_of(a))
    out["published"] = bool(a["published"])
    out["worksheet_url"] = "/worksheets/" + a["worksheet"] if a["worksheet"] else None
    out["submissions"] = int(one(con, "SELECT COUNT(DISTINCT user_id) AS n FROM submissions WHERE assignment_id = :a", a=aid)["n"])
    return out


@router.get("/assignments")
def assignments(user: dict = Mentor, con: Connection = Con):
    ids = [r["id"] for r in all_(con, "SELECT id FROM assignments ORDER BY COALESCE(cohort, ''), day, id")]
    return {"assignments": [assignment_out(con, i) for i in ids]}


@router.get("/assignments/{aid}")
def assignment(aid: str, user: dict = Mentor, con: Connection = Con):
    return assignment_out(con, aid)


@router.post("/assignments")
def assignment_create(data: dict = Body, user: dict = Mentor, con: Connection = Con):
    return save_assignment(con, user, None, data)


@router.post("/assignments/{aid}")
def assignment_update(aid: str, data: dict = Body, user: dict = Mentor, con: Connection = Con):
    return save_assignment(con, user, aid, data)


def utc_iso(value, message) -> str | None:
    if not value:
        return None
    d = grading.parse_iso(value)
    if not d:
        raise ApiError(400, message)
    return d.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def save_assignment(con: Connection, user: dict, aid: str | None, data: dict) -> dict:
    title = clean(data.get("title"), 120)
    if not title:
        raise ApiError(400, "Give the assignment a title.")
    try:
        day = int(data.get("day"))
    except (TypeError, ValueError):
        day = 0
    if not 1 <= day <= 999:
        raise ApiError(400, "Day must be a number from 1 to 999.")
    lines = lambda k: [clean(x, 300) for x in (data.get(k) or []) if isinstance(x, str) and x.strip()][:30]
    questions = []
    for q in (data.get("questions") or [])[:60]:
        if not isinstance(q, dict):
            continue
        n = len(questions) + 1
        qt, marks, bonus = clean(q.get("title"), 160), num(q.get("marks")), num(q.get("bonus") or 0)
        if not qt:
            raise ApiError(400, "Question %d needs a title." % n)
        if marks is None or not 0 < marks <= 1000:
            raise ApiError(400, "Question %d needs marks above 0." % n)
        if bonus is None or not 0 <= bonus <= 1000:
            raise ApiError(400, "Question %d bonus must be 0 or more." % n)
        text = str(q.get("text") or "").replace("\r\n", "\n").strip()[:4000]
        questions.append({"n": n, "title": qt, "marks": tidy(marks), "bonus": tidy(bonus), "text": text})
    if not questions:
        raise ApiError(400, "Add at least one question with marks.")
    due = utc_iso(data.get("due_at"), "That due date isn't valid.")
    prefix = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("file_prefix") or ""))[:60] or "Day%d_Practice_" % day
    publish_at = utc_iso(data.get("publish_at"), "That opening time isn't valid.")
    cohort = None
    if data.get("cohort"):
        c = get_cohort(con, data.get("cohort"))
        if not c:
            raise ApiError(400, "That cohort doesn't exist.")
        cohort = c["name"]
    spec = dumps({"topics": lines("topics"), "instructions": lines("instructions"), "questions": questions,
                  "checklist": lines("checklist"), "strict": bool(data.get("strict", True))})
    values = dict(day=day, title=title, subtitle=clean(data.get("subtitle"), 240) or None, spec=spec,
                  total=tidy(sum(q["marks"] for q in questions)), bonus=tidy(sum(q["bonus"] for q in questions)),
                  due_at=due, file_prefix=prefix, published=1 if data.get("published", True) else 0,
                  publish_at=publish_at, cohort=cohort, updated_by=user["id"], updated_at=now_iso())
    if aid is None:
        base = aid = "day-%d" % day
        n = 2
        while one(con, "SELECT 1 FROM assignments WHERE id = :id", id=aid):
            aid = "%s-%d" % (base, n)
            n += 1
        insert(con, "assignments", id=aid, created_by=user["id"], created_at=now_iso(), **values)
        log_activity(con, user["id"], "assignment_created", "Day %d: %s%s" % (day, title, " (%s)" % cohort if cohort else ""))
    else:
        get_assignment(con, aid)
        run(con, "UPDATE assignments SET " + ", ".join(f"{k} = :{k}" for k in values) + " WHERE id = :id", id=aid, **values)
        log_activity(con, user["id"], "assignment_updated", "Day %d: %s" % (day, title))
    grading.clear_cache()
    return assignment_out(con, aid)


@router.post("/assignments/{aid}/worksheet")
def worksheet(aid: str, data: dict = Body, user: dict = Mentor, con: Connection = Con):
    a = get_assignment(con, aid)
    filename = str(data.get("filename") or "")
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    if ext not in WORKSHEET_TYPES:
        raise ApiError(400, "Upload the worksheet as a .docx, .pdf, .ipynb, .txt or .md file.")
    try:
        content = base64.b64decode(str(data.get("content") or ""), validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(400, "The file didn't upload correctly. Try again.")
    if not content or len(content) > MAX_UPLOAD:
        raise ApiError(400, "The worksheet must be between 1 byte and 10 MB.")
    name = "%s-worksheet%s" % (aid, ext)
    upsert(con, "worksheet_files", ["name"], {"name": name, "content": content, "uploaded_at": now_iso()})
    if a["worksheet"] and a["worksheet"] != name:
        run(con, "DELETE FROM worksheet_files WHERE name = :n", n=a["worksheet"])
    run(con, "UPDATE assignments SET worksheet = :n WHERE id = :id", n=name, id=aid)
    log_activity(con, user["id"], "worksheet_uploaded", "Day %d: %s" % (a["day"], filename[:80]))
    return assignment_out(con, aid)


@router.post("/sheet")
def read_sheet(data: dict = Body, user: dict = Mentor):
    filename = str(data.get("filename") or "")[:160]
    try:
        content = base64.b64decode(str(data.get("content") or ""), validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(400, "The file didn't upload correctly. Try again.")
    if not content or len(content) > MAX_UPLOAD:
        raise ApiError(400, "The sheet must be between 1 byte and 10 MB.")
    try:
        return sheet_reader.parse(filename, content)
    except sheet_reader.SheetError as e:
        raise ApiError(400, str(e))
    except Exception:   # a strange file shouldn't break the editor
        raise ApiError(400, "VybeLab couldn't read that sheet. Check it opens in Word, or fill the form by hand.")
