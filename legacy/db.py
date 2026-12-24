"""Database, login IDs and notebook checks shared by server.py and manage.py.

Python 3.9+ standard library only.
"""
import hashlib
import os
import hmac
import json
import re
import secrets
import sqlite3
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
UPLOADS = DATA / "uploads"
DB_PATH = DATA / "vybelab.db"
ASSIGNMENTS_FILE = ROOT / "assignments.json"
ISSUED_FILE = DATA / "issued_logins.csv"

PBKDF2_ITERATIONS = 200_000
LOGIN_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id          INTEGER PRIMARY KEY,
  role        TEXT    NOT NULL DEFAULT 'student',   -- 'student' or 'mentor'
  name        TEXT    NOT NULL,
  email       TEXT    UNIQUE,                       -- optional for students
  student_id  TEXT    UNIQUE,                       -- username: what students (and the admin) log in with, e.g. C4-001
  last_login_at TEXT,
  batch       TEXT,
  login_hash  TEXT    NOT NULL,
  active      INTEGER NOT NULL DEFAULT 1,
  created_at  TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS cohorts (
  id          INTEGER PRIMARY KEY,
  name        TEXT    NOT NULL UNIQUE,              -- e.g. Cohort 4 (students' users.batch holds this name)
  code        TEXT    NOT NULL UNIQUE,              -- e.g. C4, the start of each Student ID
  created_at  TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash  TEXT PRIMARY KEY,
  user_id     INTEGER NOT NULL REFERENCES users(id),
  expires_at  REAL    NOT NULL
);
CREATE TABLE IF NOT EXISTS assignments (
  id            TEXT PRIMARY KEY,
  day           INTEGER NOT NULL,
  title         TEXT    NOT NULL,
  subtitle      TEXT,
  spec          TEXT    NOT NULL,      -- JSON: topics, instructions, questions, checklist
  total         INTEGER NOT NULL,
  bonus         INTEGER NOT NULL DEFAULT 0,
  due_at        TEXT,                  -- ISO time or NULL
  worksheet     TEXT,                  -- file name in static/worksheets
  file_prefix   TEXT,                  -- e.g. Day1_Practice_
  published     INTEGER NOT NULL DEFAULT 1,
  publish_at    TEXT,                  -- ISO time: hidden from students until then (NULL = straight away)
  cohort        TEXT,                  -- cohort name; NULL = every cohort
  created_by    INTEGER,               -- mentor or admin who added it
  created_at    TEXT,
  updated_by    INTEGER,
  updated_at    TEXT
);
CREATE TABLE IF NOT EXISTS activity (
  id            INTEGER PRIMARY KEY,
  user_id       INTEGER,               -- who did it (mentor, admin or student)
  kind          TEXT    NOT NULL,      -- login, assignment_created, graded, returned, unlocked, student_added, ...
  detail        TEXT,
  at            TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_activity_user ON activity(user_id, at);
CREATE TABLE IF NOT EXISTS submissions (
  id            INTEGER PRIMARY KEY,
  user_id       INTEGER NOT NULL REFERENCES users(id),
  assignment_id TEXT    NOT NULL REFERENCES assignments(id),
  version       INTEGER NOT NULL,
  filename      TEXT    NOT NULL,
  stored_path   TEXT    NOT NULL,
  size          INTEGER NOT NULL,
  note          TEXT,
  checks        TEXT,                  -- JSON from inspect_notebook()
  submitted_at  TEXT    NOT NULL,
  status        TEXT    NOT NULL DEFAULT 'submitted',  -- 'submitted', 'graded' or 'returned'
  score         REAL,
  marks         TEXT,                  -- JSON: [{n, marks, bonus}] per question
  grade         TEXT,
  feedback      TEXT,
  graded_at     TEXT,
  graded_by     INTEGER REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_sub_user ON submissions(user_id, assignment_id);
CREATE TABLE IF NOT EXISTS drafts (
  user_id       INTEGER NOT NULL REFERENCES users(id),
  assignment_id TEXT    NOT NULL REFERENCES assignments(id),
  cells         TEXT    NOT NULL,      -- JSON from the in-portal code editor
  updated_at    TEXT    NOT NULL,
  PRIMARY KEY (user_id, assignment_id)
);

CREATE TABLE IF NOT EXISTS integrity (
  user_id       INTEGER NOT NULL REFERENCES users(id),
  assignment_id TEXT    NOT NULL REFERENCES assignments(id),
  leaves        INTEGER NOT NULL DEFAULT 0,   -- times the student left the page while working (strict mode)
  pastes        INTEGER NOT NULL DEFAULT 0,   -- copy or paste attempts that were blocked
  locked_at     TEXT,                         -- set when leaves reaches the limit; a mentor can unlock
  unlocks       INTEGER NOT NULL DEFAULT 0,
  events        TEXT    NOT NULL DEFAULT '[]',
  PRIMARY KEY (user_id, assignment_id)
);
"""


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    return con


def init():
    con = connect()
    migrate_users(con)
    con.executescript(SCHEMA)
    cols = {r["name"] for r in con.execute("PRAGMA table_info(submissions)")}
    if "marks" not in cols:
        con.execute("ALTER TABLE submissions ADD COLUMN marks TEXT")
    cols = {r["name"] for r in con.execute("PRAGMA table_info(assignments)")}
    for col in ("publish_at TEXT", "cohort TEXT", "created_by INTEGER", "created_at TEXT", "updated_by INTEGER", "updated_at TEXT"):
        if col.split()[0] not in cols:
            con.execute("ALTER TABLE assignments ADD COLUMN " + col)
    if "last_login_at" not in {r["name"] for r in con.execute("PRAGMA table_info(users)")}:
        con.execute("ALTER TABLE users ADD COLUMN last_login_at TEXT")
    sync_assignments(con)
    sync_cohorts(con)
    seed_admin(con)
    con.commit()
    return con


def migrate_users(con):
    """Older databases: make email optional and add student_id (SQLite needs the table rebuilt for that)."""
    cols = {r["name"]: r for r in con.execute("PRAGMA table_info(users)")}
    if not cols or "student_id" in cols:
        return
    con.commit()
    con.execute("PRAGMA foreign_keys = OFF")
    con.executescript("""
      BEGIN;
      CREATE TABLE users_new (
        id INTEGER PRIMARY KEY, role TEXT NOT NULL DEFAULT 'student', name TEXT NOT NULL,
        email TEXT UNIQUE, student_id TEXT UNIQUE, batch TEXT, login_hash TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
      INSERT INTO users_new (id, role, name, email, batch, login_hash, active, created_at)
        SELECT id, role, name, email, batch, login_hash, active, created_at FROM users;
      DROP TABLE users;
      ALTER TABLE users_new RENAME TO users;
      COMMIT;
    """)
    con.execute("PRAGMA foreign_keys = ON")


# First admin login, created on the first run only. On a public server, set VYBELAB_ADMIN_PASSWORD before
# the first start, or change the password in the admin panel's Settings straight away.
ADMIN_USERNAME = os.environ.get("VYBELAB_ADMIN_USERNAME") or "vadmb"
ADMIN_FIRST_PASSWORD = os.environ.get("VYBELAB_ADMIN_PASSWORD") or "vadmb"


def seed_admin(con):
    """Create the admin account the first time the app runs."""
    if not con.execute("SELECT 1 FROM users WHERE role = 'admin'").fetchone():
        con.execute("INSERT INTO users (role, name, student_id, login_hash, created_at) VALUES ('admin', 'Admin', ?, ?, ?)",
                    (ADMIN_USERNAME, hash_password(ADMIN_FIRST_PASSWORD), now_iso()))


def log_activity(con, user_id, kind, detail=""):
    """Record what someone did, for the admin panel. The caller commits."""
    con.execute("INSERT INTO activity (user_id, kind, detail, at) VALUES (?,?,?,?)", (user_id, kind, str(detail or "")[:300], now_iso()))


def delete_student(con, uid):
    """Remove a student and everything they handed in. Returns upload paths to delete after commit. The caller commits."""
    paths = [r[0] for r in con.execute("SELECT stored_path FROM submissions WHERE user_id = ?", (uid,))]
    for table in ("submissions", "drafts", "integrity", "sessions"):
        con.execute("DELETE FROM %s WHERE user_id = ?" % table, (uid,))
    con.execute("UPDATE submissions SET graded_by = NULL WHERE graded_by = ?", (uid,))
    con.execute("DELETE FROM users WHERE id = ?", (uid,))
    return paths


def remove_files(paths):
    for rel in paths:
        try:
            (DATA / rel).unlink()
        except OSError:
            pass


def cohort_code(name):
    """A short code for a cohort name: 'Cohort 4' -> C4, 'Batch 01' -> B01, 'Morning' -> MORN."""
    words = re.findall(r"[A-Za-z]+|\d+", name or "")
    digits = "".join(w for w in words if w.isdigit())
    letters = "".join(w[0] for w in words if not w.isdigit()).upper()
    code = (letters + digits) if digits else "".join(w for w in words if not w.isdigit()).upper()[:4]
    return code or "C"


def add_cohort(con, name, code=None):
    """Create a cohort and return its row. The caller commits."""
    name = " ".join((name or "").split())[:40]
    if not name:
        raise ValueError("Give the cohort a name, such as Cohort 4.")
    if con.execute("SELECT 1 FROM cohorts WHERE name = ? COLLATE NOCASE", (name,)).fetchone():
        raise ValueError("There is already a cohort called %s." % name)
    code = re.sub(r"[^A-Z0-9]", "", (code or cohort_code(name)).upper())[:8] or "C"
    base, n = code, 2
    while con.execute("SELECT 1 FROM cohorts WHERE code = ?", (code,)).fetchone():
        code = "%s%d" % (base, n)
        n += 1
    con.execute("INSERT INTO cohorts (name, code, created_at) VALUES (?,?,?)", (name, code, now_iso()))
    return con.execute("SELECT * FROM cohorts WHERE name = ?", (name,)).fetchone()


def get_cohort(con, name, create=False):
    name = " ".join((name or "").split())[:40]
    if not name:
        return None
    row = con.execute("SELECT * FROM cohorts WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
    if not row and create:
        row = add_cohort(con, name)
    return row


def next_student_id(con, cohort):
    """The next free Student ID in a cohort: C4-001, C4-002, ..."""
    prefix = cohort["code"] + "-"
    used = [r[0] for r in con.execute("SELECT student_id FROM users WHERE student_id LIKE ?", (prefix + "%",))]
    nums = [int(s[len(prefix):]) for s in used if s[len(prefix):].isdigit()]
    n = max(nums, default=0) + 1
    while con.execute("SELECT 1 FROM users WHERE student_id = ?", ("%s%03d" % (prefix, n),)).fetchone():
        n += 1
    return "%s%03d" % (prefix, n)


def sync_cohorts(con):
    """Every student batch is a cohort, and every student in one has a Student ID."""
    for (batch,) in con.execute("SELECT DISTINCT batch FROM users WHERE role = 'student' AND batch IS NOT NULL AND batch != ''").fetchall():
        get_cohort(con, batch, create=True)
    for u in con.execute("SELECT * FROM users WHERE role = 'student' AND student_id IS NULL ORDER BY id").fetchall():
        c = get_cohort(con, u["batch"] or "Unassigned", create=True)
        con.execute("UPDATE users SET student_id = ?, batch = ? WHERE id = ?", (next_student_id(con, c), c["name"], u["id"]))


def sync_assignments(con):
    """Add assignments from assignments.json that aren't in the database yet.

    Mentors edit assignments in the mentor dashboard, so this never overwrites one that exists."""
    if not ASSIGNMENTS_FILE.exists():
        return
    for a in json.loads(ASSIGNMENTS_FILE.read_text(encoding="utf-8")):
        spec = {k: a.get(k, []) for k in ("topics", "instructions", "questions", "checklist")}
        con.execute(
            """INSERT INTO assignments (id, day, title, subtitle, spec, total, bonus, due_at, worksheet, file_prefix, published)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO NOTHING""",
            (a["id"], a["day"], a["title"], a.get("subtitle"), json.dumps(spec), a["total"], a.get("bonus", 0),
             a.get("due_at"), a.get("worksheet"), a.get("file_prefix"), 1 if a.get("published", True) else 0),
        )


class ApiError(Exception):
    """An error the API sends back as {"error": msg} with this HTTP status."""
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


# ---------- login IDs ----------

def normalize_login_id(value):
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def new_login_id(role="student"):
    """Mentors get a login ID like VM-K7Q2-M9XD; students get a password like K7Q2-M9XD."""
    part = lambda: "".join(secrets.choice(LOGIN_ALPHABET) for _ in range(4))
    return "VM-%s-%s" % (part(), part()) if role == "mentor" else "%s-%s" % (part(), part())


def normalize_student_id(value):
    """Usernames keep the case they were given; logging in ignores case."""
    return re.sub(r"\s+", "", (value or ""))[:32]


def find_username(con, username):
    return con.execute("SELECT * FROM users WHERE student_id = ? COLLATE NOCASE", (normalize_student_id(username),)).fetchone()


def hash_login_id(login_id):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", normalize_login_id(login_id).encode(), salt, PBKDF2_ITERATIONS)
    return "pbkdf2_sha256$%d$%s$%s" % (PBKDF2_ITERATIONS, salt.hex(), digest.hex())


def hash_password(password):
    """A password someone chose (exact, case matters). Generated login IDs use hash_login_id instead."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", str(password).encode(), salt, PBKDF2_ITERATIONS)
    return "pbkdf2_exact$%d$%s$%s" % (PBKDF2_ITERATIONS, salt.hex(), digest.hex())


def check_login_id(login_id, stored):
    try:
        scheme, iterations, salt, digest = stored.split("$")
        value = str(login_id or "") if scheme == "pbkdf2_exact" else normalize_login_id(login_id)
        test = hashlib.pbkdf2_hmac("sha256", value.encode(), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(test.hex(), digest)
    except (ValueError, AttributeError):
        return False


def normalize_email(value):
    return (value or "").strip().lower()


# ---------- notebook checks ----------

def _src(cell):
    s = cell.get("source", "")
    return "".join(s) if isinstance(s, list) else (s or "")


def inspect_notebook(nb, filename, file_prefix, question_count):
    """Mirror of the checks the browser shows before upload. Warnings never block a submission."""
    cells = nb.get("cells") or []
    code = [c for c in cells if isinstance(c, dict) and c.get("cell_type") == "code"]
    filled = [c for c in code if _src(c).strip()]
    error_cells = [i + 1 for i, c in enumerate(filled) if any(o.get("output_type") == "error" for o in c.get("outputs") or [] if isinstance(o, dict))]
    not_run = sum(1 for c in filled if c.get("execution_count") is None)
    comments = sum(1 for c in filled for line in _src(c).splitlines() if line.strip().startswith("#"))
    name_ok = bool(file_prefix) and filename.lower().startswith(file_prefix.lower()) and filename.lower().endswith(".ipynb") \
        and len(filename) > len(file_prefix) + len(".ipynb")
    return {
        "code_cells": len(filled),
        "markdown_cells": sum(1 for c in cells if isinstance(c, dict) and c.get("cell_type") == "markdown"),
        "not_run": not_run,
        "error_cells": error_cells,
        "comment_lines": comments,
        "name_ok": name_ok,
        "expected_cells": question_count,
    }


# ---------- users ----------

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


ISSUED_HEADER = ["name", "email", "batch", "login_id", "issued_at", "student_id"]


def record_issued(rows):
    """Append [name, email, cohort, password, issued_at, student_id] rows to the private issued-logins file."""
    DATA.mkdir(parents=True, exist_ok=True)
    if ISSUED_FILE.exists():
        lines = ISSUED_FILE.read_text(encoding="utf-8").splitlines(True)
        if lines and "student_id" not in lines[0]:   # older file: add the new column to the header
            lines[0] = ",".join(ISSUED_HEADER) + "\n"
            ISSUED_FILE.write_text("".join(lines), encoding="utf-8")
    new_file = not ISSUED_FILE.exists()
    with ISSUED_FILE.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(ISSUED_HEADER)
        w.writerows(rows)


def add_user(con, name, email, batch=None, role="student", student_id=None, password=None):
    """Create a user and return [name, email, cohort, password, issued_at, student_id]. The caller commits.

    Students need a name and a cohort; email is optional and the Student ID is made up if not given.
    Mentors need a name and an email."""
    email = normalize_email(email) or None
    name = " ".join((name or "").split())[:80]
    if not name:
        raise ValueError("Enter the student's name." if role == "student" else "Enter a name.")
    if email and (not EMAIL_RE.match(email) or len(email) > 120):
        raise ValueError("%s isn't a valid email." % email)
    if role == "mentor" and not email:
        raise ValueError("Mentors need an email to log in.")
    if email and con.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        raise ValueError("%s already has a login. Give them a new password instead." % email)
    cohort = None
    if role == "student":
        cohort = get_cohort(con, batch or "Unassigned", create=True)
        student_id = normalize_student_id(student_id)
        if student_id:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{1,31}", student_id):
                raise ValueError("Username %s can only use letters, numbers, dots, - and _." % student_id)
            if find_username(con, student_id):
                raise ValueError("Username %s is already taken." % student_id)
        else:
            student_id = next_student_id(con, cohort)
    else:
        student_id = None
    password = str(password or "").strip()
    if password and len(password) < 4:
        raise ValueError("The password for %s is too short. Use at least 4 characters." % name)
    if password:
        login_hash = hash_password(password)
    else:
        password = new_login_id(role)
        login_hash = hash_login_id(password)
    con.execute("INSERT INTO users (role, name, email, student_id, batch, login_hash, created_at) VALUES (?,?,?,?,?,?,?)",
                (role, name, email, student_id, cohort["name"] if cohort else None, login_hash, now_iso()))
    return [name, email or "", cohort["name"] if cohort else "mentor", password, now_iso(), student_id or ""]


def reset_login(con, user, password=None):
    """Give a user a new password (chosen, or made up), end their sessions and return the issued row. The caller commits."""
    password = str(password or "").strip()
    if password and len(password) < 4:
        raise ValueError("Use at least 4 characters for the password.")
    login_id = password or new_login_id(user["role"])
    con.execute("UPDATE users SET login_hash = ?, active = 1 WHERE id = ?",
                (hash_password(login_id) if password else hash_login_id(login_id), user["id"]))
    con.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
    return [user["name"], user["email"] or "", user["batch"] or ("mentor" if user["role"] == "mentor" else ""), login_id, now_iso(),
            user["student_id"] or ""]


# ---------- grades and leaderboard ----------

MINUS = "\u2212"


def grade_letter(pct):
    if pct is None:
        return None
    return ("A+" if pct >= 97 else "A" if pct >= 93 else "A" + MINUS if pct >= 90 else
            "B" if pct >= 80 else "C" if pct >= 70 else "D" if pct >= 60 else "F")


def parse_iso(value):
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def week_start():
    """Monday 00:00 of this week, in the server's local time zone."""
    now = datetime.now().astimezone()
    return (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


def _board(con, since=None, until=None, batch=None):
    rows = con.execute(
        """SELECT s.user_id, s.assignment_id, s.score, s.graded_at, a.total, a.cohort, u.name, u.batch
           FROM submissions s JOIN users u ON u.id = s.user_id JOIN assignments a ON a.id = s.assignment_id
           WHERE u.role = 'student' AND u.active = 1 AND s.status = 'graded' AND s.score IS NOT NULL
             AND s.version = (SELECT MAX(version) FROM submissions WHERE user_id = s.user_id AND assignment_id = s.assignment_id)"""
    ).fetchall()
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
    waiting = {(r["user_id"], r["assignment_id"]) for r in con.execute(
        """SELECT s.user_id, s.assignment_id FROM submissions s WHERE s.status = 'submitted'
             AND s.version = (SELECT MAX(version) FROM submissions WHERE user_id = s.user_id AND assignment_id = s.assignment_id)""")}
    people = {}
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
        pct = p["earned"] / possible * 100 if possible else 0
        p.update(of=len(counted), possible=tidy_num(possible), earned=round(p["earned"], 2), score=round(pct, 1),
                 grade=grade_letter(pct))
        out.append(p)
    out.sort(key=lambda p: (-p["score"], -p["raw"], -p["graded"], p["name"].lower()))
    for i, p in enumerate(out):
        p["rank"] = i + 1
    return out


def tidy_num(v):
    return int(v) if float(v).is_integer() else round(v, 2)


def leaderboard(con, period="all", batch=None):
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
