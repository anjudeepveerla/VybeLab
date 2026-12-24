"""Demo data for local development: a cohort, two students, a mentor, and Day 1 and Day 2.

    uv run python backend/scripts/seed.py

Safe to run again: anything that already exists is left alone. Never run it on a real server.
"""
import _path  # noqa: F401

from app import bootstrap
from app.config import settings
from app.db import engine
from app.services.users import add_user, find_username, get_cohort

STUDENTS = [("Asha Rao", "asha.rao@vybeschool.test", "asha", "asha1234"),
            ("Ravi Kumar", "ravi.kumar@vybeschool.test", "ravi", "ravi1234")]
MENTOR = ("Demo Mentor", "mentor@vybeschool.test", "VM-DEMO-2026")


def main() -> None:
    if settings().production:
        raise SystemExit("Refusing to add demo accounts when ENV=production.")
    bootstrap.init()   # schema, Day 1 and Day 2, admin
    with engine().begin() as con:
        get_cohort(con, "Batch 01", create=True)
        for name, email, username, password in STUDENTS:
            if not find_username(con, username):
                add_user(con, name, email, "Batch 01", role="student", student_id=username, password=password)
        name, email, login_id = MENTOR
        if not con.exec_driver_sql("SELECT 1 FROM users WHERE email = ?", (email,)).first():
            add_user(con, name, email, role="mentor", password=login_id)
    print("Demo accounts (local only):")
    print("  students  /login         asha / asha1234   ravi / ravi1234")
    print("  mentor    /mentor        mentor@vybeschool.test / VM-DEMO-2026")
    print("  admin     /admin         %s / (VYBELAB_ADMIN_PASSWORD, or the one printed on first start)" % settings().vybelab_admin_username)


if __name__ == "__main__":
    main()
