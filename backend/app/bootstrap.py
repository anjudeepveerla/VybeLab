"""Start-up: bring the schema up to date, add Day 1 and Day 2 on the first run, and create the admin account."""
import json
import secrets
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

from .config import ASSIGNMENTS_FILE, BACKEND, settings
from .db import dumps, engine, insert, now_iso, one, scalar
from .services.users import hash_password


def alembic_config() -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.attributes["skip_logging"] = True   # keep the server's own log format
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option("sqlalchemy.url", settings().db_url.replace("%", "%%"))
    return cfg


def migrate() -> None:
    command.upgrade(alembic_config(), "head")


def seed_assignments(con, path: Path = ASSIGNMENTS_FILE) -> int:
    """First run only: add the assignments in assignments.json. After that, mentors edit them in the dashboard."""
    if scalar(con, "SELECT COUNT(*) FROM assignments") or not path.exists():
        return 0
    n = 0
    for a in json.loads(path.read_text(encoding="utf-8")):
        spec = {k: a.get(k, []) for k in ("topics", "instructions", "questions", "checklist")}
        spec["strict"] = bool(a.get("strict", True))
        insert(con, "assignments", id=a["id"], day=a["day"], title=a["title"], subtitle=a.get("subtitle"), spec=dumps(spec),
               total=a["total"], bonus=a.get("bonus", 0), due_at=a.get("due_at"), worksheet=a.get("worksheet"),
               file_prefix=a.get("file_prefix"), published=1 if a.get("published", True) else 0, created_at=now_iso())
        n += 1
    return n


def seed_admin(con) -> None:
    """Create the admin account the first time the app runs. There is no built-in default password."""
    if one(con, "SELECT 1 FROM users WHERE role = 'admin'"):
        return
    s = settings()
    password = s.vybelab_admin_password
    if not password:
        password = secrets.token_urlsafe(12)
        print("\n  VybeLab admin created. Username: %s  Password: %s\n  Set VYBELAB_ADMIN_PASSWORD to choose it yourself."
              " Change it in the admin panel's Settings.\n" % (s.vybelab_admin_username, password), file=sys.stderr, flush=True)
    username = s.vybelab_admin_username
    insert(con, "users", role="admin", name="Admin", student_id=username, username_lc=username.lower(),
           login_hash=hash_password(password), active=1, created_at=now_iso())


def init() -> None:
    settings().check()
    migrate()
    with engine().begin() as con:
        seed_assignments(con)
        seed_admin(con)
