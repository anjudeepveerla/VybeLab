"""The student side: assignments, code drafts, strict-mode events, submissions."""
import base64
import binascii
import hashlib
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.engine import Connection

from .. import auth
from ..db import all_, dumps, get_con, insert, loads, now_iso, one, run, upsert
from ..errors import ApiError, bad_request
from ..services import grading
from ..services.assignments import (LEAVE_LIMIT, VISIBLE, assignment_summary, integrity_row, integrity_state, is_strict,
                                    public_submission, spec_of, visible_assignment)
from ..services.notebook import inspect_notebook, parse_notebook
from ..services.users import first_name

router = APIRouter()

MAX_UPLOAD = 10 * 1024 * 1024      # 10 MB notebook
MAX_DRAFT = 512 * 1024             # code + outputs saved from the in-portal editor


def clean(value, limit):
    return " ".join(str(value or "").split())[:limit]


def decode_upload(data: dict) -> bytes:
    try:
        return base64.b64decode(str(data.get("content") or ""), validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(400, "The file didn't upload correctly. Try again.")


@router.get("/api/assignments")
def list_assignments(user: dict = Depends(auth.student_user), con: Connection = Depends(get_con)):
    latest = {r["assignment_id"]: r for r in all_(con, "SELECT * FROM submissions WHERE user_id = :u", u=user["id"])}
    integ = {r["assignment_id"]: r for r in all_(con, "SELECT * FROM integrity WHERE user_id = :u", u=user["id"])}
    rows = all_(con, "SELECT * FROM assignments WHERE " + VISIBLE + " ORDER BY day", now=now_iso(), cohort=user["batch"] or "")
    board = grading.leaderboard(con, "all", user["batch"] or None)
    mine = next((p for p in board if p["user_id"] == user["id"]), None)
    return {"assignments": [assignment_summary(a, latest.get(a["id"]), integ.get(a["id"])) for a in rows],
            "rank": mine["rank"] if mine else None, "ranked": len(board),
            "score": mine["score"] if mine else None, "grade": mine["grade"] if mine else None}


@router.get("/api/assignments/{aid}")
def assignment_detail(aid: str, user: dict = Depends(auth.student_user), con: Connection = Depends(get_con)):
    a = visible_assignment(con, aid, user)
    sub = one(con, "SELECT * FROM submissions WHERE user_id = :u AND assignment_id = :a", u=user["id"], a=aid)
    integ = integrity_row(con, user["id"], aid)
    out = assignment_summary(a, sub, integ)
    out.update(spec_of(a))
    out["strict"] = is_strict(a)
    out["integrity"] = integrity_state(integ)
    out["worksheet_url"] = "/worksheets/" + a["worksheet"] if a["worksheet"] else None
    out["file_prefix"] = a["file_prefix"]
    out["expected_filename"] = "%s%s.ipynb" % (a["file_prefix"] or "", first_name(user["name"]))
    out["submissions"] = [public_submission(sub)] if sub else []
    return out


@router.post("/api/assignments/{aid}/submissions")
def submit(aid: str, data: dict = Depends(auth.json_body), user: dict = Depends(auth.student_user),
           con: Connection = Depends(get_con)):
    a = visible_assignment(con, aid, user)
    filename = str(data.get("filename") or "").strip()[:160]
    note = str(data.get("note") or "").strip()[:1000]
    if not filename.lower().endswith(".ipynb"):
        raise ApiError(400, "Upload a Jupyter notebook (.ipynb file).")
    content = decode_upload(data)
    if not content:
        raise ApiError(400, "That file is empty.")
    if len(content) > MAX_UPLOAD:
        raise ApiError(413, "That file is too large. Notebooks can be up to 10 MB.")
    nb = parse_notebook(content)
    if nb is None:
        raise ApiError(400, "This file isn't a valid Jupyter notebook. Open it in Jupyter, save it, and upload it again.")

    latest = one(con, "SELECT * FROM submissions WHERE user_id = :u AND assignment_id = :a", u=user["id"], a=aid)
    if latest and latest["status"] == "graded":
        raise ApiError(409, "Your mentor has already graded this assignment. Ask them if you need to resubmit.")
    if is_strict(a):
        integ = integrity_row(con, user["id"], aid)
        if integ and integ["locked_at"]:
            raise ApiError(423, "Day %d is locked because you left the portal %d times while working. Talk to your mentor." % (a["day"], LEAVE_LIMIT))
        if data.get("source") != "editor":
            raise ApiError(400, "Day %d must be written in the portal's code editor. Uploads aren't allowed for this day." % a["day"])
    checks = inspect_notebook(nb, filename, a["file_prefix"], len(spec_of(a).get("questions", [])))
    checks["late"] = grading.is_late(a["due_at"])
    if data.get("source") == "editor":
        checks["source"] = "editor"
    if latest and latest["status"] == "returned" and latest["feedback"]:
        checks["changes_asked"] = latest["feedback"]   # keep what the mentor asked for, for the next review
    # version counts how many times the student has submitted; only the newest submission is kept
    version = (latest["version"] + 1) if latest else 1
    if latest:
        run(con, "DELETE FROM submission_files WHERE submission_id = :id", id=latest["id"])
        run(con, "DELETE FROM submissions WHERE id = :id", id=latest["id"])
    sid = insert(con, "submissions", user_id=user["id"], assignment_id=aid, version=version, filename=filename,
                 size=len(content), note=note or None, checks=dumps(checks), submitted_at=now_iso(), status="submitted")
    insert(con, "submission_files", submission_id=sid, content=content, sha256=hashlib.sha256(content).hexdigest())
    row = one(con, "SELECT * FROM submissions WHERE id = :id", id=sid)
    return JSONResponse({"submission": public_submission(row)}, status_code=201)


@router.get("/api/assignments/{aid}/draft")
def get_draft(aid: str, user: dict = Depends(auth.student_user), con: Connection = Depends(get_con)):
    visible_assignment(con, aid, user)
    row = one(con, "SELECT * FROM drafts WHERE user_id = :u AND assignment_id = :a", u=user["id"], a=aid)
    return {"cells": loads(row["cells"]) if row else None, "updated_at": row["updated_at"] if row else None}


async def draft_body(request: Request) -> dict:
    """The draft's JSON. Its size is checked before the body is read, so an oversized draft is refused cheaply."""
    if int(request.headers.get("content-length") or 0) > MAX_DRAFT:
        raise ApiError(413, "Your code is too long to save. Clear some long outputs and try again.")
    return await auth.json_body(request)


@router.post("/api/assignments/{aid}/draft")
def save_draft(aid: str, data: dict = Depends(draft_body), user: dict = Depends(auth.student_user),
               con: Connection = Depends(get_con)):
    a = visible_assignment(con, aid, user)
    if is_strict(a):
        row = integrity_row(con, user["id"], aid)
        if row and row["locked_at"]:
            raise ApiError(423, "Day %d is locked. Your code can't be changed." % a["day"])
    cells = data.get("cells")
    if not isinstance(cells, list) or len(cells) > 60 or not all(isinstance(c, dict) for c in cells):
        raise bad_request()
    body = dumps(cells)
    digest = hashlib.sha256(body.encode()).hexdigest()
    old = one(con, "SELECT cells_hash, updated_at FROM drafts WHERE user_id = :u AND assignment_id = :a", u=user["id"], a=aid)
    if old and old["cells_hash"] == digest:
        return {"ok": True, "updated_at": old["updated_at"]}   # nothing changed: skip the write
    now = now_iso()
    upsert(con, "drafts", ["user_id", "assignment_id"],
           {"user_id": user["id"], "assignment_id": aid, "cells": body, "cells_hash": digest, "updated_at": now})
    return {"ok": True, "updated_at": now}


@router.post("/api/assignments/{aid}/integrity")
def log_integrity(aid: str, data: dict = Depends(auth.json_body), user: dict = Depends(auth.student_user),
                  con: Connection = Depends(get_con)):
    """Strict mode: the page reports each time the student leaves it, or tries to copy or paste."""
    a = visible_assignment(con, aid, user)
    kind = data.get("kind")
    if kind not in ("leave", "paste") or not is_strict(a):
        raise bad_request()
    row = integrity_row(con, user["id"], aid)
    graded = one(con, "SELECT 1 FROM submissions WHERE user_id = :u AND assignment_id = :a AND status = 'graded'",
                 u=user["id"], a=aid)
    if not (graded or (row and row["locked_at"])):
        now = now_iso()
        events = (loads(row["events"], []) if row else [])
        events = (events + [{"kind": kind, "at": now, "detail": clean(data.get("detail"), 80)}])[-100:]
        leaves = (row["leaves"] if row else 0) + (kind == "leave")
        pastes = (row["pastes"] if row else 0) + (kind == "paste")
        locked = now if leaves >= LEAVE_LIMIT else None
        upsert(con, "integrity", ["user_id", "assignment_id"],
               {"user_id": user["id"], "assignment_id": aid, "leaves": leaves, "pastes": pastes, "locked_at": locked,
                "unlocks": row["unlocks"] if row else 0, "events": dumps(events)})
        row = integrity_row(con, user["id"], aid)
    return integrity_state(row)


@router.post("/api/submissions/{sid}/delete")
def delete_submission(sid: int, data: dict = Depends(auth.json_body), user: dict = Depends(auth.student_user),
                      con: Connection = Depends(get_con)):
    """A student can delete their own submission until a mentor grades it."""
    row = one(con, "SELECT * FROM submissions WHERE id = :id AND user_id = :u", id=sid, u=user["id"])
    if not row:
        raise ApiError(404, "That submission doesn't exist. It may already be deleted.")
    if row["status"] == "graded":
        raise ApiError(409, "Your mentor has already graded this submission, so it can't be deleted.")
    a = one(con, "SELECT * FROM assignments WHERE id = :id", id=row["assignment_id"])
    integ = integrity_row(con, user["id"], row["assignment_id"])
    if a and is_strict(a) and integ and integ["locked_at"]:
        raise ApiError(423, "Day %d is locked, so its submission can't be deleted. Talk to your mentor." % a["day"])
    run(con, "DELETE FROM submission_files WHERE submission_id = :id", id=sid)
    run(con, "DELETE FROM submissions WHERE id = :id", id=sid)
    return {"ok": True}


@router.get("/api/submissions/{sid}/file")
def download(sid: int, user: dict = Depends(auth.student_user), con: Connection = Depends(get_con)):
    row = one(con, "SELECT * FROM submissions WHERE id = :id AND user_id = :u", id=sid, u=user["id"])
    return submission_file(con, row)


def submission_file(con: Connection, row: dict | None) -> Response:
    if not row:
        raise ApiError(404, "Not found.")
    f = one(con, "SELECT content FROM submission_files WHERE submission_id = :id", id=row["id"])
    if not f:
        raise ApiError(404, "That file is missing from the server.")
    name = re.sub(r"[^A-Za-z0-9._-]", "_", row["filename"])
    return Response(bytes(f["content"]), media_type="application/x-ipynb+json",
                    headers={"Content-Disposition": 'attachment; filename="%s"' % name, "Cache-Control": "no-store"})
