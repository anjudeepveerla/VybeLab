#!/usr/bin/env python3
"""VybeLab portal server: landing page, student portal and mentor dashboard.

Run:  python3 server.py            (http://localhost:8740)
      python3 server.py --port 9000 --host 0.0.0.0
Python 3.9+ standard library only.
"""
import argparse
import base64
import binascii
import csv
import io
import math
import hashlib
import json
import mimetypes
import re
import secrets
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import admin_api
import sheet_reader
import db

STATIC = db.ROOT / "static"
MAX_UPLOAD = 10 * 1024 * 1024          # 10 MB notebook
MAX_BODY = 15 * 1024 * 1024            # base64 + JSON overhead
MAX_DRAFT = 512 * 1024                 # code + outputs saved from the in-portal editor
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("text/javascript", ".mjs")
SESSION_SECONDS = 14 * 24 * 3600
COOKIE = "vl_session"
PORTAL_PATHS = {"/login", "/portal", "/app"}
MENTOR_PATHS = {"/mentor", "/mentor/login"}
ADMIN_PATHS = {"/admin", "/admin/login"}
WORKSHEET_TYPES = {".docx", ".pdf", ".ipynb", ".txt", ".md"}
LEAVE_LIMIT = 3   # strict mode: leaving the page this many times locks the day


def is_strict(a):
    return bool(json.loads(a["spec"]).get("strict", True))


def integrity_state(row):
    return {"leaves": row["leaves"] if row else 0, "pastes": row["pastes"] if row else 0,
            "locked": bool(row and row["locked_at"]), "locked_at": row["locked_at"] if row else None,
            "unlocks": row["unlocks"] if row else 0, "limit": LEAVE_LIMIT}


LATEST = ("s.version = (SELECT MAX(version) FROM submissions "
          "WHERE user_id = s.user_id AND assignment_id = s.assignment_id)")

_fail_lock = threading.Lock()
_fails = {}                             # key -> [timestamps]
FAIL_WINDOW, FAIL_LIMIT = 600, 8


ApiError = db.ApiError


def too_many_fails(*keys):
    cutoff = time.time() - FAIL_WINDOW
    with _fail_lock:
        for k in keys:
            _fails[k] = [t for t in _fails.get(k, []) if t > cutoff]
        return any(len(_fails[k]) >= FAIL_LIMIT for k in keys)


def record_fail(*keys):
    with _fail_lock:
        for k in keys:
            _fails.setdefault(k, []).append(time.time())


def clear_fails(*keys):
    with _fail_lock:
        for k in keys:
            _fails.pop(k, None)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def first_name(name):
    part = re.sub(r"[^A-Za-z]", "", (name or "").split()[0] if name else "")
    return part[:1].upper() + part[1:] if part else "YourName"


def is_late(due_at):
    if not due_at:
        return False
    try:
        return datetime.now(timezone.utc) > datetime.fromisoformat(due_at)
    except ValueError:
        return False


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
    return int(v) if float(v).is_integer() else v


def clean(value, limit):
    return " ".join(str(value or "").split())[:limit]


def short_name(name):
    parts = (name or "").split()
    if not parts:
        return "Student"
    return parts[0] + (" " + parts[-1][0].upper() + "." if len(parts) > 1 else "")


def csv_cell(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def warnings_of(checks):
    c = checks or {}
    n = 0
    n += 1 if c.get("not_run") else 0
    n += 1 if c.get("error_cells") else 0
    n += 1 if c.get("code_cells", 0) < c.get("expected_cells", 0) else 0
    n += 1 if c.get("comment_lines", 0) < c.get("expected_cells", 0) else 0
    n += 0 if c.get("name_ok", True) else 1
    return n


def public_submission(row):
    return {
        "id": row["id"], "version": row["version"], "filename": row["filename"], "size": row["size"],
        "note": row["note"], "checks": json.loads(row["checks"] or "{}"), "submitted_at": row["submitted_at"],
        "status": row["status"], "score": row["score"], "grade": row["grade"], "feedback": row["feedback"],
        "graded_at": row["graded_at"], "marks": json.loads(row["marks"]) if row["marks"] else None,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "VybeLab/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def do_GET(self):
        self.dispatch("GET")

    def do_HEAD(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    # ---------- plumbing ----------

    def dispatch(self, method):
        path = urlparse(self.path).path
        self.body_read = False
        try:
            if path.startswith("/api/"):
                self.api(method, path)
            elif method == "GET":
                self.static(path)
            else:
                raise ApiError(405, "Method not allowed.")
        except ApiError as e:
            extra = None
            if not self.body_read and int(self.headers.get("Content-Length") or 0) > 0:
                # The request's body was never read (refused early), so this connection can't be reused safely.
                self.close_connection = True
                extra = {"Connection": "close"}
            self.send_json(e.status, {"error": e.msg}, extra)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self.close_connection = True
            self.send_json(500, {"error": "Something went wrong on the server. Please try again."}, {"Connection": "close"})

    def send_bytes(self, status, body, ctype, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, status, data, extra=None):
        headers = {"Cache-Control": "no-store"}
        headers.update(extra or {})
        self.send_bytes(status, json.dumps(data).encode(), "application/json; charset=utf-8", headers)

    def read_json(self):
        if self.headers.get("X-VybeLab") != "1":
            raise ApiError(403, "Request blocked.")
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ApiError(413, "That file is too large. Notebooks can be up to 10 MB.")
        raw = self.rfile.read(length) if length else b"{}"
        self.body_read = True
        try:
            data = json.loads(raw)
        except ValueError:
            raise ApiError(400, "Bad request.")
        if not isinstance(data, dict):
            raise ApiError(400, "Bad request.")
        return data

    def static(self, path):
        if path in ("/", "/index.html"):
            target = STATIC / "index.html"
        elif path.rstrip("/") in PORTAL_PATHS:
            target = STATIC / "portal.html"
        elif path.rstrip("/") in MENTOR_PATHS:
            target = STATIC / "mentor.html"
        elif path.rstrip("/") in ADMIN_PATHS:
            target = STATIC / "admin.html"
        else:
            target = (STATIC / path.lstrip("/")).resolve()
            if STATIC.resolve() not in target.parents:
                raise ApiError(404, "Not found.")
        if not target.is_file():
            raise ApiError(404, "Not found.")
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix == ".woff2":
            ctype = "font/woff2"
        fresh = target.suffix in (".html", ".css") or target.parent.name in ("worksheets", "static")
        extra = {"Cache-Control": "no-cache" if fresh else "public, max-age=3600"}
        if target.parent.name == "pyodide":
            extra["Cache-Control"] = "public, max-age=2592000, immutable"   # versioned Python runtime
        if target.suffix == ".html":
            ctype += "; charset=utf-8"
        if target.parent.name == "worksheets":
            extra["Content-Disposition"] = 'attachment; filename="%s"' % target.name
        self.send_bytes(200, target.read_bytes(), ctype, extra)

    # ---------- auth ----------

    def session_token(self):
        jar = cookies.SimpleCookie(self.headers.get("Cookie") or "")
        return jar[COOKIE].value if COOKIE in jar else None

    def current_user(self, con, role="student"):
        token = self.session_token()
        if not token:
            raise ApiError(401, "Please log in.")
        row = con.execute(
            """SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = ? AND s.expires_at > ? AND u.active = 1""",
            (token_hash(token), time.time())).fetchone()
        if not row:
            raise ApiError(401, "Your session has ended. Please log in again.")
        if role and row["role"] != role and not (role == "mentor" and row["role"] == "admin"):   # the admin can use the mentor tools
            raise ApiError(403, "This page is for %ss." % role)
        return row

    def cookie_header(self, token, max_age):
        return "%s=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d" % (COOKIE, token, max_age)

    # ---------- API ----------

    def api(self, method, path):
        con = db.connect()
        try:
            self.api_routes(con, method, path)
        finally:
            con.close()

    def api_routes(self, con, method, path):
        if path == "/api/login" and method == "POST":
            return self.login(con)
        if path == "/api/logout" and method == "POST":
            self.read_json()
            token = self.session_token()
            if token:
                con.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))
                con.commit()
            return self.send_json(200, {"ok": True}, {"Set-Cookie": self.cookie_header("", 0)})

        if path == "/api/me" and method == "GET":
            try:
                user = self.current_user(con, role=None)
            except ApiError:
                return self.send_json(200, {"user": None})
            return self.send_json(200, {"user": {"name": user["name"], "email": user["email"], "batch": user["batch"],
                                                 "username": user["student_id"], "first_name": first_name(user["name"]),
                                                 "role": user["role"]}})
        if path == "/api/leaderboard" and method == "GET":
            return self.public_leaderboard(con)
        if path.startswith("/api/mentor/"):
            return self.mentor_routes(con, method, path)
        if path.startswith("/api/admin/"):
            return admin_api.handle(self, con, method, path)
        user = self.current_user(con)
        if path == "/api/assignments" and method == "GET":
            return self.list_assignments(con, user)
        m = re.fullmatch(r"/api/assignments/([a-z0-9-]+)", path)
        if m and method == "GET":
            return self.assignment_detail(con, user, m.group(1))
        m = re.fullmatch(r"/api/assignments/([a-z0-9-]+)/submissions", path)
        if m and method == "POST":
            return self.submit(con, user, m.group(1))
        m = re.fullmatch(r"/api/assignments/([a-z0-9-]+)/draft", path)
        if m and method == "GET":
            return self.get_draft(con, user, m.group(1))
        if m and method == "POST":
            return self.save_draft(con, user, m.group(1))
        m = re.fullmatch(r"/api/assignments/([a-z0-9-]+)/integrity", path)
        if m and method == "POST":
            return self.log_integrity(con, user, m.group(1))
        m = re.fullmatch(r"/api/submissions/(\d+)/file", path)
        if m and method == "GET":
            return self.download(con, user, int(m.group(1)))
        m = re.fullmatch(r"/api/submissions/(\d+)/delete", path)
        if m and method == "POST":
            return self.delete_submission(con, user, int(m.group(1)))
        raise ApiError(404, "Not found.")

    def login(self, con):
        data = self.read_json()
        ident = str(data.get("username") or data.get("email") or "").strip()
        login_id = str(data.get("password") or data.get("login_id") or "")
        role = data.get("role") if data.get("role") in ("mentor", "admin") else "student"
        ip = self.client_address[0]
        key = "user:" + ident.lower()
        if too_many_fails("ip:" + ip, key):
            raise ApiError(429, "Too many attempts. Wait 10 minutes and try again, or ask your mentor for help.")
        if "@" in ident:
            user = con.execute("SELECT * FROM users WHERE email = ? AND active = 1", (db.normalize_email(ident),)).fetchone()
        else:
            user = db.find_username(con, ident)
            user = user if user and user["active"] else None
        if not user or user["role"] != role or not db.check_login_id(login_id, user["login_hash"]):
            record_fail("ip:" + ip, key)
            raise ApiError(401, {"student": "That username and password don't match. Check both and try again.",
                                 "mentor": "That email and login ID don't match. Check both and try again.",
                                 "admin": "That admin username and password don't match."}[role])
        clear_fails(key)
        con.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (db.now_iso(), user["id"]))
        db.log_activity(con, user["id"], "login")
        token = secrets.token_urlsafe(32)
        con.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
        con.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?,?,?)",
                    (token_hash(token), user["id"], time.time() + SESSION_SECONDS))
        con.commit()
        self.send_json(200, {"ok": True, "name": user["name"], "role": user["role"]},
                       {"Set-Cookie": self.cookie_header(token, SESSION_SECONDS)})

    def latest_by_assignment(self, con, user_id):
        rows = con.execute(
            """SELECT * FROM submissions s WHERE user_id = ? AND version =
                 (SELECT MAX(version) FROM submissions WHERE user_id = s.user_id AND assignment_id = s.assignment_id)""",
            (user_id,)).fetchall()
        return {r["assignment_id"]: r for r in rows}

    def assignment_summary(self, a, latest, integ=None):
        spec = json.loads(a["spec"])
        return {
            "strict": bool(spec.get("strict", True)), "locked": bool(integ and integ["locked_at"]),
            "id": a["id"], "day": a["day"], "title": a["title"], "subtitle": a["subtitle"],
            "total": a["total"], "bonus": a["bonus"], "due_at": a["due_at"], "late": is_late(a["due_at"]),
            "questions": len(spec.get("questions", [])),
            "latest": public_submission(latest) if latest else None,
        }

    VISIBLE = "published = 1 AND (publish_at IS NULL OR publish_at <= ?) AND (cohort IS NULL OR cohort = ?)"

    def list_assignments(self, con, user):
        latest = self.latest_by_assignment(con, user["id"])
        integ = {r["assignment_id"]: r for r in con.execute("SELECT * FROM integrity WHERE user_id = ?", (user["id"],))}
        rows = con.execute("SELECT * FROM assignments WHERE " + self.VISIBLE + " ORDER BY day",
                           (db.now_iso(), user["batch"] or "")).fetchall()
        board = db.leaderboard(con, "all", user["batch"] or None)
        mine = next((p for p in board if p["user_id"] == user["id"]), None)
        self.send_json(200, {"assignments": [self.assignment_summary(a, latest.get(a["id"]), integ.get(a["id"])) for a in rows],
                             "rank": mine["rank"] if mine else None, "ranked": len(board),
                             "score": mine["score"] if mine else None, "grade": mine["grade"] if mine else None})

    def get_assignment(self, con, aid, user):
        a = con.execute("SELECT * FROM assignments WHERE id = ? AND " + self.VISIBLE,
                        (aid, db.now_iso(), user["batch"] or "")).fetchone()
        if not a:
            raise ApiError(404, "That assignment doesn't exist.")
        return a

    def assignment_detail(self, con, user, aid):
        a = self.get_assignment(con, aid, user)
        subs = con.execute("SELECT * FROM submissions WHERE user_id = ? AND assignment_id = ? ORDER BY version DESC",
                           (user["id"], aid)).fetchall()
        integ = self.integrity_row(con, user["id"], aid)
        out = self.assignment_summary(a, subs[0] if subs else None, integ)
        out.update(json.loads(a["spec"]))
        out["strict"] = is_strict(a)
        out["integrity"] = integrity_state(integ)
        out["worksheet_url"] = "/worksheets/" + a["worksheet"] if a["worksheet"] else None
        out["file_prefix"] = a["file_prefix"]
        out["expected_filename"] = "%s%s.ipynb" % (a["file_prefix"] or "", first_name(user["name"]))
        out["submissions"] = [public_submission(s) for s in subs]
        self.send_json(200, out)

    def submit(self, con, user, aid):
        a = self.get_assignment(con, aid, user)
        data = self.read_json()
        filename = str(data.get("filename") or "").strip()[:160]
        note = str(data.get("note") or "").strip()[:1000]
        if not filename.lower().endswith(".ipynb"):
            raise ApiError(400, "Upload a Jupyter notebook (.ipynb file).")
        try:
            content = base64.b64decode(str(data.get("content") or ""), validate=True)
        except (binascii.Error, ValueError):
            raise ApiError(400, "The file didn't upload correctly. Try again.")
        if not content:
            raise ApiError(400, "That file is empty.")
        if len(content) > MAX_UPLOAD:
            raise ApiError(413, "That file is too large. Notebooks can be up to 10 MB.")
        try:
            nb = json.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "This file isn't a valid Jupyter notebook. Open it in Jupyter, save it, and upload it again.")
        if not isinstance(nb, dict) or not isinstance(nb.get("cells"), list):
            raise ApiError(400, "This file isn't a valid Jupyter notebook. Open it in Jupyter, save it, and upload it again.")

        latest = con.execute("SELECT * FROM submissions WHERE user_id = ? AND assignment_id = ? ORDER BY version DESC LIMIT 1",
                             (user["id"], aid)).fetchone()
        if latest and latest["status"] == "graded":
            raise ApiError(409, "Your mentor has already graded this assignment. Ask them if you need to resubmit.")

        if is_strict(a):
            if self.integrity_row(con, user["id"], aid) and self.integrity_row(con, user["id"], aid)["locked_at"]:
                raise ApiError(423, "Day %d is locked because you left the portal %d times while working. Talk to your mentor." % (a["day"], LEAVE_LIMIT))
            if data.get("source") != "editor":
                raise ApiError(400, "Day %d must be written in the portal's code editor. Uploads aren't allowed for this day." % a["day"])
        spec = json.loads(a["spec"])
        checks = db.inspect_notebook(nb, filename, a["file_prefix"], len(spec.get("questions", [])))
        checks["late"] = is_late(a["due_at"])
        if data.get("source") == "editor":
            checks["source"] = "editor"
        if latest and latest["status"] == "returned" and latest["feedback"]:
            checks["changes_asked"] = latest["feedback"]   # keep what the mentor asked for, for the next review
        # version counts how many times the student has submitted; only the newest submission is kept
        version = (latest["version"] + 1) if latest else 1
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename)[:120]
        folder = db.UPLOADS / ("u%d" % user["id"]) / aid
        folder.mkdir(parents=True, exist_ok=True)
        stored = folder / ("v%d_%s" % (version, safe))
        stored.write_bytes(content)
        cur = con.execute(
            """INSERT INTO submissions (user_id, assignment_id, version, filename, stored_path, size, note, checks, submitted_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (user["id"], aid, version, filename, str(stored.relative_to(db.DATA)), len(content), note or None,
             json.dumps(checks), db.now_iso()))
        # A new submission replaces the old one: delete earlier submissions and their files.
        old = con.execute("SELECT id, stored_path FROM submissions WHERE user_id = ? AND assignment_id = ? AND id != ?",
                          (user["id"], aid, cur.lastrowid)).fetchall()
        con.execute("DELETE FROM submissions WHERE user_id = ? AND assignment_id = ? AND id != ?",
                    (user["id"], aid, cur.lastrowid))
        con.commit()
        for o in old:
            try:
                (db.DATA / o["stored_path"]).unlink()
            except OSError:
                pass
        row = con.execute("SELECT * FROM submissions WHERE id = ?", (cur.lastrowid,)).fetchone()
        self.send_json(201, {"submission": public_submission(row)})

    def get_draft(self, con, user, aid):
        self.get_assignment(con, aid, user)
        row = con.execute("SELECT * FROM drafts WHERE user_id = ? AND assignment_id = ?", (user["id"], aid)).fetchone()
        self.send_json(200, {"cells": json.loads(row["cells"]) if row else None,
                             "updated_at": row["updated_at"] if row else None})

    def integrity_row(self, con, uid, aid):
        return con.execute("SELECT * FROM integrity WHERE user_id = ? AND assignment_id = ?", (uid, aid)).fetchone()

    def log_integrity(self, con, user, aid):
        """Strict mode: the page reports each time the student leaves it, or tries to copy or paste."""
        a = self.get_assignment(con, aid, user)
        data = self.read_json()
        kind = data.get("kind")
        if kind not in ("leave", "paste") or not is_strict(a):
            raise ApiError(400, "Bad request.")
        row = self.integrity_row(con, user["id"], aid)
        graded = con.execute("SELECT 1 FROM submissions WHERE user_id = ? AND assignment_id = ? AND status = 'graded'",
                             (user["id"], aid)).fetchone()
        if not (graded or (row and row["locked_at"])):
            now = db.now_iso()
            events = json.loads(row["events"]) if row else []
            events = (events + [{"kind": kind, "at": now, "detail": clean(data.get("detail"), 80)}])[-100:]
            leaves = (row["leaves"] if row else 0) + (kind == "leave")
            pastes = (row["pastes"] if row else 0) + (kind == "paste")
            locked = now if leaves >= LEAVE_LIMIT else None
            con.execute("""INSERT INTO integrity (user_id, assignment_id, leaves, pastes, locked_at, events) VALUES (?,?,?,?,?,?)
                           ON CONFLICT(user_id, assignment_id) DO UPDATE SET leaves = excluded.leaves, pastes = excluded.pastes,
                           locked_at = excluded.locked_at, events = excluded.events""",
                        (user["id"], aid, leaves, pastes, locked, json.dumps(events)))
            con.commit()
            row = self.integrity_row(con, user["id"], aid)
        self.send_json(200, integrity_state(row))

    def save_draft(self, con, user, aid):
        a = self.get_assignment(con, aid, user)
        if is_strict(a):
            row = self.integrity_row(con, user["id"], aid)
            if row and row["locked_at"]:
                raise ApiError(423, "Day %d is locked. Your code can't be changed." % a["day"])
        if int(self.headers.get("Content-Length") or 0) > MAX_DRAFT:
            raise ApiError(413, "Your code is too long to save. Clear some long outputs and try again.")
        data = self.read_json()
        cells = data.get("cells")
        if not isinstance(cells, list) or len(cells) > 60 or not all(isinstance(c, dict) for c in cells):
            raise ApiError(400, "Bad request.")
        now = db.now_iso()
        con.execute("""INSERT INTO drafts (user_id, assignment_id, cells, updated_at) VALUES (?,?,?,?)
                       ON CONFLICT(user_id, assignment_id) DO UPDATE SET cells = excluded.cells, updated_at = excluded.updated_at""",
                    (user["id"], aid, json.dumps(cells), now))
        con.commit()
        self.send_json(200, {"ok": True, "updated_at": now})

    def delete_submission(self, con, user, sid):
        """A student can delete their own submission until a mentor grades it."""
        self.read_json()
        row = con.execute("SELECT * FROM submissions WHERE id = ? AND user_id = ?", (sid, user["id"])).fetchone()
        if not row:
            raise ApiError(404, "That submission doesn't exist. It may already be deleted.")
        if row["status"] == "graded":
            raise ApiError(409, "Your mentor has already graded this submission, so it can't be deleted.")
        a = con.execute("SELECT * FROM assignments WHERE id = ?", (row["assignment_id"],)).fetchone()
        integ = self.integrity_row(con, user["id"], row["assignment_id"])
        if a and is_strict(a) and integ and integ["locked_at"]:
            raise ApiError(423, "Day %d is locked, so its submission can't be deleted. Talk to your mentor." % a["day"])
        con.execute("DELETE FROM submissions WHERE id = ?", (sid,))
        con.commit()
        try:
            (db.DATA / row["stored_path"]).unlink()
        except OSError:
            pass
        self.send_json(200, {"ok": True})

    def download(self, con, user, sid):
        row = con.execute("SELECT * FROM submissions WHERE id = ? AND user_id = ?", (sid, user["id"])).fetchone()
        self.send_submission_file(row)

    def submission_path(self, row):
        if not row:
            raise ApiError(404, "Not found.")
        path = (db.DATA / row["stored_path"]).resolve()
        if db.DATA.resolve() not in path.parents or not path.is_file():
            raise ApiError(404, "That file is missing from the server.")
        return path

    def send_submission_file(self, row):
        path = self.submission_path(row)
        name = re.sub(r'[^A-Za-z0-9._-]', "_", row["filename"])
        self.send_bytes(200, path.read_bytes(), "application/x-ipynb+json",
                        {"Content-Disposition": 'attachment; filename="%s"' % name, "Cache-Control": "no-store"})


    # ---------- public leaderboard (landing page) ----------

    def public_leaderboard(self, con):
        def rows(board):
            return [{"name": short_name(p["name"]), "graded": "%d/%d" % (p["graded"], p["of"]), "score": p["score"],
                     "grade": p["grade"], "move": p["move"]} for p in board[:10]]
        self.send_json(200, {"week": rows(db.leaderboard(con, "week")), "all": rows(db.leaderboard(con, "all"))})

    # ---------- mentor ----------

    def mentor_routes(self, con, method, path):
        user = self.current_user(con, role="mentor")
        query = parse_qs(urlparse(self.path).query)
        arg = lambda k: (query.get(k) or [""])[0].strip()[:120]
        if method == "GET":
            if path == "/api/mentor/overview":
                return self.m_overview(con, arg("cohort"))
            if path == "/api/mentor/cohorts":
                return self.send_json(200, {"cohorts": [{"name": c["name"], "code": c["code"], "students": c["students"]}
                                                        for c in admin_api.cohort_rows(con)]})
            if path == "/api/mentor/submissions":
                return self.send_json(200, {"submissions": self.m_queue(
                    con, arg("status"), arg("assignment"), arg("batch"), arg("student"), arg("q"))})
            if path == "/api/mentor/students":
                return self.m_students(con, arg("cohort"))
            if path == "/api/mentor/leaderboard":
                period = "week" if arg("period") == "week" else "all"
                return self.send_json(200, {"period": period, "batches": self.batches(con),
                                            "rows": db.leaderboard(con, period, arg("batch") or None)})
            if path == "/api/mentor/assignments":
                return self.m_assignments(con)
            if path == "/api/mentor/grades.csv":
                return self.m_export(con, arg("cohort"))
            m = re.fullmatch(r"/api/mentor/submissions/(\d+)", path)
            if m:
                return self.m_submission(con, int(m.group(1)))
            m = re.fullmatch(r"/api/mentor/submissions/(\d+)/file", path)
            if m:
                row = con.execute("SELECT * FROM submissions WHERE id = ?", (int(m.group(1)),)).fetchone()
                return self.send_submission_file(row)
            m = re.fullmatch(r"/api/mentor/assignments/([a-z0-9-]+)", path)
            if m:
                return self.send_json(200, self.m_assignment(con, m.group(1)))
        elif method == "POST":
            m = re.fullmatch(r"/api/mentor/submissions/(\d+)/review", path)
            if m:
                return self.m_review(con, user, int(m.group(1)))
            if path == "/api/mentor/students":
                return self.m_add_student(con, user)
            if path == "/api/mentor/unlock":
                return self.m_unlock(con, user)
            m = re.fullmatch(r"/api/mentor/students/(\d+)/(reset|active)", path)
            if m:
                return self.m_student_action(con, user, int(m.group(1)), m.group(2))
            if path == "/api/mentor/assignments":
                return self.m_save_assignment(con, user, None)
            if path == "/api/mentor/sheet":
                return self.m_read_sheet()
            if path == "/api/mentor/cohorts":
                return admin_api.create_cohort(self, con, user, self.read_json())
            m = re.fullmatch(r"/api/mentor/cohorts/import", path)
            if m:
                data = self.read_json()
                c = db.get_cohort(con, data.get("cohort"))
                if not c:
                    raise ApiError(400, "Choose the cohort to add these students to.")
                return admin_api.import_students(self, con, user, c, data)
            m = re.fullmatch(r"/api/mentor/assignments/([a-z0-9-]+)", path)
            if m:
                return self.m_save_assignment(con, user, m.group(1))
            m = re.fullmatch(r"/api/mentor/assignments/([a-z0-9-]+)/worksheet", path)
            if m:
                return self.m_worksheet(con, user, m.group(1))
        raise ApiError(404, "Not found.")

    def batches(self, con):
        """Cohort names, oldest first, plus any student batch that has no cohort row."""
        names = [r[0] for r in con.execute("SELECT name FROM cohorts ORDER BY created_at, name")]
        return names + [r[0] for r in con.execute(
            "SELECT DISTINCT batch FROM users WHERE role = 'student' AND batch IS NOT NULL AND batch != '' ORDER BY batch") if r[0] not in names]

    def m_read_sheet(self):
        data = self.read_json()
        filename = str(data.get("filename") or "")[:160]
        try:
            content = base64.b64decode(str(data.get("content") or ""), validate=True)
        except (binascii.Error, ValueError):
            raise ApiError(400, "The file didn't upload correctly. Try again.")
        if not content or len(content) > MAX_UPLOAD:
            raise ApiError(400, "The sheet must be between 1 byte and 10 MB.")
        try:
            out = sheet_reader.parse(filename, content)
        except sheet_reader.SheetError as e:
            raise ApiError(400, str(e))
        except Exception:   # a strange file shouldn't break the editor
            raise ApiError(400, "VybeLab couldn't read that sheet. Check it opens in Word, or fill the form by hand.")
        self.send_json(200, out)

    def queue_item(self, r):
        checks = json.loads(r["checks"] or "{}")
        return {
            "id": r["id"], "user_id": r["user_id"], "name": r["name"], "email": r["email"], "batch": r["batch"],
            "assignment_id": r["assignment_id"], "day": r["day"], "title": r["title"], "total": r["total"],
            "version": r["version"], "filename": r["filename"], "size": r["size"], "submitted_at": r["submitted_at"],
            "status": r["status"], "score": r["score"], "grade": r["grade"], "graded_at": r["graded_at"],
            "late": bool(checks.get("late")), "warnings": warnings_of(checks), "has_note": bool(r["note"]),
            "editor": checks.get("source") == "editor",
            "leaves": r["leaves"] or 0, "pastes": r["pastes"] or 0, "locked": bool(r["locked_at"]),
        }

    def m_queue(self, con, status="", aid="", batch="", student="", search=""):
        sql = """SELECT s.*, u.name, u.email, u.batch, a.day, a.title, a.total, i.leaves, i.pastes, i.locked_at
                 FROM submissions s JOIN users u ON u.id = s.user_id JOIN assignments a ON a.id = s.assignment_id
                 LEFT JOIN integrity i ON i.user_id = s.user_id AND i.assignment_id = s.assignment_id
                 WHERE u.role = 'student' AND """ + LATEST
        params = []
        if status in ("submitted", "graded", "returned"):
            sql += " AND s.status = ?"
            params.append(status)
        if aid:
            sql += " AND s.assignment_id = ?"
            params.append(aid)
        if batch:
            sql += " AND COALESCE(u.batch, '') = ?"
            params.append(batch)
        if student.isdigit():
            sql += " AND u.id = ?"
            params.append(int(student))
        search = re.sub(r"[%_]", "", search.lower())
        if search:
            sql += " AND (LOWER(u.name) LIKE ? OR u.email LIKE ?)"
            params += ["%" + search + "%"] * 2
        sql += """ ORDER BY CASE s.status WHEN 'submitted' THEN 0 WHEN 'returned' THEN 1 ELSE 2 END,
                   CASE WHEN s.status = 'submitted' THEN s.submitted_at END ASC,
                   COALESCE(s.graded_at, s.submitted_at) DESC, a.day, u.name"""
        return [self.queue_item(r) for r in con.execute(sql, params)]

    def m_overview(self, con, cohort=""):
        students = con.execute("SELECT COUNT(*) FROM users WHERE role = 'student' AND active = 1 AND (? = '' OR batch = ?)",
                               (cohort, cohort)).fetchone()[0]
        per = {}
        for r in con.execute("""SELECT s.assignment_id, s.status, s.score FROM submissions s JOIN users u ON u.id = s.user_id
                                WHERE u.role = 'student' AND u.active = 1 AND (? = '' OR u.batch = ?) AND """ + LATEST, (cohort, cohort)):
            d = per.setdefault(r["assignment_id"], {"submitted": 0, "to_review": 0, "graded": 0, "returned": 0, "scores": []})
            d["submitted"] += 1
            d[{"graded": "graded", "returned": "returned"}.get(r["status"], "to_review")] += 1
            if r["status"] == "graded" and r["score"] is not None:
                d["scores"].append(r["score"])
        out = []
        nowi = db.now_iso()
        for a in con.execute("SELECT * FROM assignments WHERE ? = '' OR cohort IS NULL OR cohort = ? ORDER BY day, id", (cohort, cohort)):
            d = per.get(a["id"], {"submitted": 0, "to_review": 0, "graded": 0, "returned": 0, "scores": []})
            avg = round(sum(d["scores"]) / len(d["scores"]) / a["total"] * 100, 1) if d["scores"] and a["total"] else None
            out.append({"id": a["id"], "day": a["day"], "title": a["title"], "total": a["total"], "bonus": a["bonus"],
                        "published": bool(a["published"]) and not (a["publish_at"] and a["publish_at"] > nowi),
                        "publish_at": a["publish_at"], "cohort": a["cohort"], "due_at": a["due_at"], "students": students,
                        "submitted": d["submitted"], "to_review": d["to_review"], "graded": d["graded"],
                        "returned": d["returned"], "missing": max(0, students - d["submitted"]), "average": avg})
        locked = [{"user_id": r["user_id"], "assignment_id": r["assignment_id"], "name": r["name"], "email": r["email"],
                   "batch": r["batch"], "day": r["day"], "title": r["title"], "leaves": r["leaves"], "pastes": r["pastes"],
                   "locked_at": r["locked_at"]}
                  for r in con.execute("""SELECT i.*, u.name, u.email, u.batch, a.day, a.title FROM integrity i
                                          JOIN users u ON u.id = i.user_id JOIN assignments a ON a.id = i.assignment_id
                                          WHERE i.locked_at IS NOT NULL AND (? = '' OR u.batch = ?)
                                          ORDER BY i.locked_at DESC""", (cohort, cohort))]
        self.send_json(200, {"students": students, "assignments": out, "batches": self.batches(con), "locked": locked,
                             **{k: sum(x[k] for x in out) for k in ("to_review", "graded", "returned")}})

    def notebook_for_review(self, row):
        try:
            nb = json.loads(self.submission_path(row).read_text(encoding="utf-8"))
        except (ApiError, OSError, UnicodeDecodeError, ValueError):
            return None
        text = lambda v: ("".join(v) if isinstance(v, list) else str(v or ""))[:20000]
        cells = []
        for c in (nb.get("cells") or [])[:400]:
            if not isinstance(c, dict) or c.get("cell_type") not in ("code", "markdown", "raw"):
                continue
            outs = []
            for o in (c.get("outputs") or [])[:20] if c.get("cell_type") == "code" else []:
                if not isinstance(o, dict):
                    continue
                kind = o.get("output_type")
                if kind == "stream":
                    outs.append({"type": "stream", "name": o.get("name"), "text": text(o.get("text"))})
                elif kind == "error":
                    outs.append({"type": "error", "ename": str(o.get("ename", ""))[:200], "evalue": str(o.get("evalue", ""))[:2000]})
                elif kind in ("execute_result", "display_data"):
                    data = o.get("data") or {}
                    out = {"type": "data", "text": text(data.get("text/plain"))}
                    for mime in ("image/png", "image/jpeg"):
                        img = text(data.get(mime)).replace("\n", "") if data.get(mime) else ""
                        if img and len(img) < 3_000_000 and re.fullmatch(r"[A-Za-z0-9+/=]+", img):
                            out["image"] = "data:%s;base64,%s" % (mime, img)
                            break
                    outs.append(out)
            cells.append({"type": c["cell_type"], "source": text(c.get("source")),
                          "count": c.get("execution_count") if isinstance(c.get("execution_count"), int) else None,
                          "outputs": outs})
        return cells

    def m_submission(self, con, sid):
        s = con.execute("SELECT * FROM submissions WHERE id = ?", (sid,)).fetchone()
        if not s:
            raise ApiError(404, "This submission was replaced by a newer one, or it doesn't exist. Open the review queue to see the latest.")
        u = con.execute("SELECT * FROM users WHERE id = ?", (s["user_id"],)).fetchone()
        a = con.execute("SELECT * FROM assignments WHERE id = ?", (s["assignment_id"],)).fetchone()
        spec = json.loads(a["spec"])
        versions = con.execute("SELECT * FROM submissions WHERE user_id = ? AND assignment_id = ? ORDER BY version DESC",
                               (s["user_id"], s["assignment_id"])).fetchall()
        queue = [q["id"] for q in self.m_queue(con, status="submitted")]
        later = [i for i in queue if i != sid]
        if sid in queue:
            later = queue[queue.index(sid) + 1:] + queue[:queue.index(sid)]
        sub = public_submission(s)
        sub["note"] = s["note"]
        self.send_json(200, {
            "submission": sub, "latest_id": versions[0]["id"], "next_id": later[0] if later else None,
            "queue_left": len(later),
            "student": {"id": u["id"], "name": u["name"], "email": u["email"], "batch": u["batch"]},
            "assignment": {"id": a["id"], "day": a["day"], "title": a["title"], "total": a["total"], "bonus": a["bonus"],
                           "due_at": a["due_at"], "questions": spec.get("questions", []),
                           "expected_filename": "%s%s.ipynb" % (a["file_prefix"] or "", first_name(u["name"]))},
            "versions": [dict(public_submission(v), note=v["note"]) for v in versions],
            "notebook": self.notebook_for_review(s),
            "strict": is_strict(a),
            "integrity": integrity_state(self.integrity_row(con, s["user_id"], s["assignment_id"])),
        })

    def m_review(self, con, mentor, sid):
        data = self.read_json()
        s = con.execute("SELECT * FROM submissions WHERE id = ?", (sid,)).fetchone()
        if not s:
            raise ApiError(404, "This submission was replaced by a newer one, or it doesn't exist. Open the review queue to see the latest.")
        latest = con.execute("SELECT * FROM submissions WHERE user_id = ? AND assignment_id = ? ORDER BY version DESC LIMIT 1",
                             (s["user_id"], s["assignment_id"])).fetchone()
        if latest["id"] != s["id"]:
            raise ApiError(409, "The student uploaded version %d after this one. Review the latest version." % latest["version"])
        a = con.execute("SELECT * FROM assignments WHERE id = ?", (s["assignment_id"],)).fetchone()
        questions = json.loads(a["spec"]).get("questions", [])
        feedback = str(data.get("feedback") or "").strip()[:4000]
        action = data.get("action")
        if action == "return":
            if not feedback:
                raise ApiError(400, "Write what the student needs to change before you send it back.")
            con.execute("""UPDATE submissions SET status = 'returned', score = NULL, grade = NULL, marks = NULL,
                           feedback = ?, graded_at = ?, graded_by = ? WHERE id = ?""",
                        (feedback, db.now_iso(), mentor["id"], sid))
            db.log_activity(con, mentor["id"], "returned", "Day %d · submission %d" % (a["day"], sid) if a else sid)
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
            pct = total / a["total"] * 100 if a["total"] else 0
            con.execute("""UPDATE submissions SET status = 'graded', score = ?, grade = ?, marks = ?, feedback = ?,
                           graded_at = ?, graded_by = ? WHERE id = ?""",
                        (tidy(round(total, 2)), db.grade_letter(pct), json.dumps(marks), feedback or None,
                         db.now_iso(), mentor["id"], sid))
            db.log_activity(con, mentor["id"], "graded", "Day %d · submission %d · %s/%s" % (a["day"], sid, tidy(round(total, 2)), tidy(a["total"])))
        else:
            raise ApiError(400, "Choose to grade it or send it back.")
        con.commit()
        queue = [q["id"] for q in self.m_queue(con, status="submitted")]
        row = con.execute("SELECT * FROM submissions WHERE id = ?", (sid,)).fetchone()
        self.send_json(200, {"submission": public_submission(row), "next_id": queue[0] if queue else None,
                             "queue_left": len(queue)})

    def m_students(self, con, cohort=""):
        board = {p["user_id"]: p for p in db.leaderboard(con, "all", cohort or None)}
        stats = {}
        for r in con.execute("SELECT s.user_id, s.status, s.submitted_at FROM submissions s WHERE " + LATEST):
            d = stats.setdefault(r["user_id"], {"submitted": 0, "graded": 0, "returned": 0, "to_review": 0, "last": None})
            d["submitted"] += 1
            d[{"graded": "graded", "returned": "returned"}.get(r["status"], "to_review")] += 1
            d["last"] = max(d["last"] or "", r["submitted_at"])
        opened = {}
        out = []
        for u in con.execute("SELECT * FROM users WHERE role = 'student' AND (? = '' OR batch = ?) ORDER BY active DESC, batch, name",
                             (cohort, cohort)):
            if u["batch"] not in opened:
                opened[u["batch"]] = len(admin_api.assigned_ids(con, u["batch"]))
            published = opened[u["batch"]]
            d = stats.get(u["id"], {"submitted": 0, "graded": 0, "returned": 0, "to_review": 0, "last": None})
            b = board.get(u["id"])
            out.append({"id": u["id"], "name": u["name"], "email": u["email"], "batch": u["batch"], "username": u["student_id"],
                        "active": bool(u["active"]), "created_at": u["created_at"], "assignments": published,
                        "submitted": d["submitted"], "graded": d["graded"], "returned": d["returned"],
                        "to_review": d["to_review"], "last_submitted": d["last"],
                        "rank": b["rank"] if b else None, "score": b["score"] if b else None,
                        "grade": b["grade"] if b else None})
        self.send_json(200, {"students": out, "batches": self.batches(con)})

    def m_unlock(self, con, mentor):
        data = self.read_json()
        try:
            uid = int(data.get("user_id"))
        except (TypeError, ValueError):
            raise ApiError(400, "Bad request.")
        aid = str(data.get("assignment_id") or "")
        row = self.integrity_row(con, uid, aid)
        if not row:
            raise ApiError(404, "Nothing to unlock.")
        events = (json.loads(row["events"]) + [{"kind": "unlock", "at": db.now_iso(), "detail": mentor["name"]}])[-100:]
        con.execute("""UPDATE integrity SET leaves = 0, locked_at = NULL, unlocks = unlocks + 1, events = ?
                       WHERE user_id = ? AND assignment_id = ?""", (json.dumps(events), uid, aid))
        db.log_activity(con, mentor["id"], "unlocked", "student %d · %s" % (uid, aid))
        con.commit()
        self.send_json(200, integrity_state(self.integrity_row(con, uid, aid)))

    def m_add_student(self, con, mentor):
        data = self.read_json()
        try:
            row = db.add_user(con, data.get("name"), data.get("email"), data.get("batch"), role="student",
                              student_id=data.get("username"), password=data.get("password"))
        except ValueError as e:
            raise ApiError(400, str(e))
        db.log_activity(con, mentor["id"], "student_added", "%s (%s) in %s" % (row[0], row[5], row[2]))
        con.commit()
        db.record_issued([row])
        self.send_json(201, {"name": row[0], "email": row[1], "login_id": row[3], "username": row[5], "cohort": row[2]})

    def m_student_action(self, con, mentor, uid, action):
        data = self.read_json()
        u = con.execute("SELECT * FROM users WHERE id = ? AND role = 'student'", (uid,)).fetchone()
        if not u:
            raise ApiError(404, "That student doesn't exist.")
        if action == "reset":
            row = db.reset_login(con, u)
            db.log_activity(con, mentor["id"], "password_reset", "%s (%s)" % (u["name"], u["student_id"]))
            con.commit()
            db.record_issued([row])
            return self.send_json(200, {"name": u["name"], "email": u["email"], "login_id": row[3], "username": u["student_id"]})
        active = 1 if data.get("active") else 0
        con.execute("UPDATE users SET active = ? WHERE id = ?", (active, uid))
        db.log_activity(con, mentor["id"], "student_reactivated" if active else "student_deactivated", "%s (%s)" % (u["name"], u["student_id"]))
        if not active:
            con.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
        con.commit()
        self.send_json(200, {"ok": True, "active": bool(active)})

    def m_assignment(self, con, aid):
        a = con.execute("SELECT * FROM assignments WHERE id = ?", (aid,)).fetchone()
        if not a:
            raise ApiError(404, "That assignment doesn't exist.")
        out = {k: a[k] for k in ("id", "day", "title", "subtitle", "total", "bonus", "due_at", "worksheet", "file_prefix",
                                 "publish_at", "cohort", "created_at", "updated_at")}
        who = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM users WHERE id IN (?, ?)", (a["created_by"], a["updated_by"]))}
        out["created_by"], out["updated_by"] = who.get(a["created_by"]), who.get(a["updated_by"])
        out.update(json.loads(a["spec"]))
        out["published"] = bool(a["published"])
        out["worksheet_url"] = "/worksheets/" + a["worksheet"] if a["worksheet"] else None
        out["submissions"] = con.execute("SELECT COUNT(DISTINCT user_id) FROM submissions WHERE assignment_id = ?",
                                         (aid,)).fetchone()[0]
        return out

    def m_assignments(self, con):
        ids = [r["id"] for r in con.execute("SELECT id FROM assignments ORDER BY COALESCE(cohort, ''), day, id")]
        self.send_json(200, {"assignments": [self.m_assignment(con, i) for i in ids]})

    def m_save_assignment(self, con, user, aid):
        data = self.read_json()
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
        due = data.get("due_at") or None
        if due:
            d = db.parse_iso(due)
            if not d:
                raise ApiError(400, "That due date isn't valid.")
            due = d.astimezone(timezone.utc).replace(microsecond=0).isoformat()
        prefix = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("file_prefix") or ""))[:60] or "Day%d_Practice_" % day
        publish_at = data.get("publish_at") or None
        if publish_at:
            d = db.parse_iso(publish_at)
            if not d:
                raise ApiError(400, "That opening time isn't valid.")
            publish_at = d.astimezone(timezone.utc).replace(microsecond=0).isoformat()
        cohort = None
        if data.get("cohort"):
            c = db.get_cohort(con, data.get("cohort"))
            if not c:
                raise ApiError(400, "That cohort doesn't exist.")
            cohort = c["name"]
        spec = json.dumps({"topics": lines("topics"), "instructions": lines("instructions"),
                           "questions": questions, "checklist": lines("checklist"),
                           "strict": bool(data.get("strict", True))})
        total = tidy(sum(q["marks"] for q in questions))
        bonus = tidy(sum(q["bonus"] for q in questions))
        values = (day, title, clean(data.get("subtitle"), 240) or None, spec, total, bonus, due, prefix,
                  1 if data.get("published", True) else 0, publish_at, cohort, user["id"], db.now_iso())
        if aid is None:
            base = aid = "day-%d" % day
            n = 2
            while con.execute("SELECT 1 FROM assignments WHERE id = ?", (aid,)).fetchone():
                aid = "%s-%d" % (base, n)
                n += 1
            con.execute("""INSERT INTO assignments (day, title, subtitle, spec, total, bonus, due_at, file_prefix, published,
                           publish_at, cohort, updated_by, updated_at, id, created_by, created_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", values + (aid, user["id"], db.now_iso()))
            db.log_activity(con, user["id"], "assignment_created", "Day %d: %s%s" % (day, title, " (%s)" % cohort if cohort else ""))
        else:
            if not con.execute("SELECT 1 FROM assignments WHERE id = ?", (aid,)).fetchone():
                raise ApiError(404, "That assignment doesn't exist.")
            con.execute("""UPDATE assignments SET day = ?, title = ?, subtitle = ?, spec = ?, total = ?, bonus = ?,
                           due_at = ?, file_prefix = ?, published = ?, publish_at = ?, cohort = ?, updated_by = ?, updated_at = ?
                           WHERE id = ?""", values + (aid,))
            db.log_activity(con, user["id"], "assignment_updated", "Day %d: %s" % (day, title))
        con.commit()
        self.send_json(200, self.m_assignment(con, aid))

    def m_worksheet(self, con, user, aid):
        a = con.execute("SELECT * FROM assignments WHERE id = ?", (aid,)).fetchone()
        if not a:
            raise ApiError(404, "That assignment doesn't exist.")
        data = self.read_json()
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
        folder = STATIC / "worksheets"
        folder.mkdir(parents=True, exist_ok=True)
        name = "%s-worksheet%s" % (aid, ext)
        (folder / name).write_bytes(content)
        if a["worksheet"] and a["worksheet"] != name:
            old = (folder / a["worksheet"]).resolve()
            if old.parent == folder.resolve() and old.is_file():
                old.unlink()
        con.execute("UPDATE assignments SET worksheet = ? WHERE id = ?", (name, aid))
        db.log_activity(con, user["id"], "worksheet_uploaded", "Day %d: %s" % (a["day"], filename[:80]))
        con.commit()
        self.send_json(200, self.m_assignment(con, aid))

    def m_export(self, con, cohort=""):
        assignments = [a for a in con.execute("SELECT * FROM assignments ORDER BY day, id").fetchall()
                       if not cohort or a["cohort"] in (None, cohort)]
        latest = {}
        for r in con.execute("SELECT s.* FROM submissions s WHERE " + LATEST):
            latest[(r["user_id"], r["assignment_id"])] = r
        board = {p["user_id"]: p for p in db.leaderboard(con, "all")}
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Student", "Email", "Batch"] + ["Day %d: %s (/%s)" % (a["day"], a["title"], tidy(a["total"])) for a in assignments]
                   + ["Score %", "Grade", "Rank"])
        for u in con.execute("SELECT * FROM users WHERE role = 'student' AND active = 1 AND (? = '' OR batch = ?) ORDER BY batch, name",
                             (cohort, cohort)):
            cells = []
            for a in assignments:
                s = latest.get((u["id"], a["id"]))
                cells.append("" if not s else tidy(s["score"]) if s["status"] == "graded" else
                             "changes requested" if s["status"] == "returned" else "to review")
            b = board.get(u["id"])
            w.writerow([csv_cell(v) for v in [u["name"], u["email"] or u["student_id"], u["batch"]] + cells +
                        [b["score"] if b else "", b["grade"] if b else "", b["rank"] if b else ""]])
        stamp = datetime.now().strftime("%Y-%m-%d")
        self.send_bytes(200, buf.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8",
                        {"Content-Disposition": 'attachment; filename="vybelab-grades-%s.csv"' % stamp,
                         "Cache-Control": "no-store"})


def main():
    ap = argparse.ArgumentParser(description="VybeLab portal server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8740)
    args = ap.parse_args()
    db.init().close()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print("VybeLab running on http://%s:%d  (students: /login, mentors: /mentor)" % (args.host, args.port), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
