"""Users, cohorts, usernames and password hashing.

Hashes keep the format the first VybeLab used (PBKDF2-SHA256, 200,000 rounds, per-user salt):
  pbkdf2_sha256$<rounds>$<salt hex>$<digest hex>   a generated login ID (case and dashes ignored)
  pbkdf2_exact$<rounds>$<salt hex>$<digest hex>    a password someone chose (exact)
Node's crypto.pbkdf2 can check the same hashes, so accounts survive a move to another backend.
"""
import hashlib
import hmac
import re
import secrets

from sqlalchemy.engine import Connection

from ..db import all_, insert, now_iso, one, run, scalar

PBKDF2_ITERATIONS = 200_000
LOGIN_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{1,31}")


# ---------- hashing ----------

def normalize_login_id(value) -> str:
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def new_login_id(role="student") -> str:
    """Mentors get a login ID like VM-K7Q2-M9XD; students get a password like K7Q2-M9XD."""
    part = lambda: "".join(secrets.choice(LOGIN_ALPHABET) for _ in range(4))
    return "VM-%s-%s" % (part(), part()) if role == "mentor" else "%s-%s" % (part(), part())


def hash_login_id(login_id) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", normalize_login_id(login_id).encode(), salt, PBKDF2_ITERATIONS)
    return "pbkdf2_sha256$%d$%s$%s" % (PBKDF2_ITERATIONS, salt.hex(), digest.hex())


def hash_password(password) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", str(password).encode(), salt, PBKDF2_ITERATIONS)
    return "pbkdf2_exact$%d$%s$%s" % (PBKDF2_ITERATIONS, salt.hex(), digest.hex())


def check_login_id(login_id, stored) -> bool:
    try:
        scheme, iterations, salt, digest = stored.split("$")
        value = str(login_id or "") if scheme == "pbkdf2_exact" else normalize_login_id(login_id)
        test = hashlib.pbkdf2_hmac("sha256", value.encode(), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(test.hex(), digest)
    except (ValueError, AttributeError):
        return False


# ---------- names ----------

def normalize_email(value) -> str:
    return (value or "").strip().lower()


def normalize_student_id(value) -> str:
    """Usernames keep the case they were given; logging in ignores case."""
    return re.sub(r"\s+", "", (value or ""))[:32]


def clean_name(value, limit) -> str:
    return " ".join(str(value or "").split())[:limit]


def find_username(con: Connection, username) -> dict | None:
    lc = normalize_student_id(username).lower()
    return one(con, "SELECT * FROM users WHERE username_lc = :u", u=lc) if lc else None


def first_name(name) -> str:
    part = re.sub(r"[^A-Za-z]", "", (name or "").split()[0] if name else "")
    return part[:1].upper() + part[1:] if part else "YourName"


def short_name(name) -> str:
    parts = (name or "").split()
    if not parts:
        return "Student"
    return parts[0] + (" " + parts[-1][0].upper() + "." if len(parts) > 1 else "")


# ---------- cohorts ----------

def cohort_code(name) -> str:
    """A short code for a cohort name: 'Cohort 4' -> C4, 'Batch 01' -> B01, 'Morning' -> MORN."""
    words = re.findall(r"[A-Za-z]+|\d+", name or "")
    digits = "".join(w for w in words if w.isdigit())
    letters = "".join(w[0] for w in words if not w.isdigit()).upper()
    code = (letters + digits) if digits else "".join(w for w in words if not w.isdigit()).upper()[:4]
    return code or "C"


def add_cohort(con: Connection, name, code=None) -> dict:
    name = clean_name(name, 40)
    if not name:
        raise ValueError("Give the cohort a name, such as Cohort 4.")
    if one(con, "SELECT 1 FROM cohorts WHERE name_lc = :n", n=name.lower()):
        raise ValueError("There is already a cohort called %s." % name)
    code = re.sub(r"[^A-Z0-9]", "", (code or cohort_code(name)).upper())[:8] or "C"
    base, n = code, 2
    while one(con, "SELECT 1 FROM cohorts WHERE code = :c", c=code):
        code = "%s%d" % (base, n)
        n += 1
    insert(con, "cohorts", name=name, name_lc=name.lower(), code=code, created_at=now_iso())
    return one(con, "SELECT * FROM cohorts WHERE name_lc = :n", n=name.lower())


def get_cohort(con: Connection, name, create=False) -> dict | None:
    name = clean_name(name, 40)
    if not name:
        return None
    row = one(con, "SELECT * FROM cohorts WHERE name_lc = :n", n=name.lower())
    if not row and create:
        row = add_cohort(con, name)
    return row


def cohort_names(con: Connection) -> list[str]:
    return [r["name"] for r in all_(con, "SELECT name FROM cohorts ORDER BY created_at, name")]


def next_student_id(con: Connection, cohort: dict) -> str:
    """The next free username in a cohort: C4-001, C4-002, ..."""
    prefix = cohort["code"] + "-"
    used = [r["student_id"] for r in all_(con, "SELECT student_id FROM users WHERE username_lc LIKE :p",
                                          p=prefix.lower() + "%")]
    nums = [int(s[len(prefix):]) for s in used if s and s[len(prefix):].isdigit()]
    n = max(nums, default=0) + 1
    while find_username(con, "%s%03d" % (prefix, n)):
        n += 1
    return "%s%03d" % (prefix, n)


# ---------- users ----------

def add_user(con: Connection, name, email, batch=None, role="student", student_id=None, password=None) -> list:
    """Create a user and return [name, email, cohort, password, issued_at, username].

    Students need a name; email is optional and the username is made up if not given.
    Mentors need a name and an email. The password is returned once and never stored in plain text."""
    email = normalize_email(email) or None
    name = clean_name(name, 80)
    if not name:
        raise ValueError("Enter the student's name." if role == "student" else "Enter a name.")
    if email and (not EMAIL_RE.match(email) or len(email) > 120):
        raise ValueError("%s isn't a valid email." % email)
    if role == "mentor" and not email:
        raise ValueError("Mentors need an email to log in.")
    if email and one(con, "SELECT 1 FROM users WHERE email = :e", e=email):
        raise ValueError("%s already has a login. Give them a new password instead." % email)
    cohort = None
    if role == "student":
        cohort = get_cohort(con, batch or "Unassigned", create=True)
        student_id = normalize_student_id(student_id)
        if student_id:
            if not USERNAME_RE.fullmatch(student_id):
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
    insert(con, "users", role=role, name=name, email=email, student_id=student_id,
           username_lc=student_id.lower() if student_id else None, batch=cohort["name"] if cohort else None,
           login_hash=login_hash, active=1, created_at=now_iso())
    return [name, email or "", cohort["name"] if cohort else "mentor", password, now_iso(), student_id or ""]


def reset_login(con: Connection, user: dict, password=None) -> list:
    """Give a user a new password (chosen, or made up), end their sessions and return the issued row."""
    password = str(password or "").strip()
    if password and len(password) < 4:
        raise ValueError("Use at least 4 characters for the password.")
    login_id = password or new_login_id(user["role"])
    run(con, "UPDATE users SET login_hash = :h, active = 1 WHERE id = :id",
        h=hash_password(login_id) if password else hash_login_id(login_id), id=user["id"])
    run(con, "DELETE FROM sessions WHERE user_id = :id", id=user["id"])
    return [user["name"], user["email"] or "", user["batch"] or ("mentor" if user["role"] == "mentor" else ""),
            login_id, now_iso(), user["student_id"] or ""]


def delete_student(con: Connection, uid: int) -> None:
    """Remove a student and everything they handed in (notebook files go with their submissions)."""
    run(con, "DELETE FROM submission_files WHERE submission_id IN (SELECT id FROM submissions WHERE user_id = :u)", u=uid)
    for table in ("submissions", "drafts", "integrity", "sessions"):
        run(con, f"DELETE FROM {table} WHERE user_id = :u", u=uid)
    run(con, "UPDATE submissions SET graded_by = NULL WHERE graded_by = :u", u=uid)
    run(con, "DELETE FROM users WHERE id = :u", u=uid)


def count(con: Connection, sql: str, **params) -> int:
    return int(scalar(con, sql, **params) or 0)
