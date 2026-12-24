"""VybeLab command line.

    uv run python backend/scripts/manage.py add-mentor "Priya Shah" priya@example.com
    uv run python backend/scripts/manage.py reset-login priya@example.com      (or a student's username)
    uv run python backend/scripts/manage.py list-students [cohort]

New logins are printed once. They are never saved in plain text.
"""
import argparse

import _path  # noqa: F401

from app import bootstrap
from app.db import all_, engine, one
from app.services.users import add_user, find_username, normalize_email, reset_login


def main() -> None:
    ap = argparse.ArgumentParser(description="VybeLab command line")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("add-mentor", help="add a mentor and print their login ID")
    m.add_argument("name")
    m.add_argument("email")
    r = sub.add_parser("reset-login", help="give a mentor or student a new login and print it")
    r.add_argument("who", help="email or username")
    ls = sub.add_parser("list-students", help="list students")
    ls.add_argument("cohort", nargs="?")
    args = ap.parse_args()

    bootstrap.init()
    with engine().begin() as con:
        if args.cmd == "add-mentor":
            try:
                row = add_user(con, args.name, args.email, role="mentor")
            except ValueError as e:
                raise SystemExit(str(e))
            print("Mentor added. Email: %s  Login ID: %s" % (row[1], row[3]))
        elif args.cmd == "reset-login":
            who = args.who.strip()
            user = one(con, "SELECT * FROM users WHERE email = :e", e=normalize_email(who)) if "@" in who else find_username(con, who)
            if not user or user["role"] == "admin":
                raise SystemExit("No mentor or student with that email or username.")
            row = reset_login(con, user)
            print("New login for %s: %s" % (user["name"], row[3]))
        else:
            rows = all_(con, """SELECT name, student_id, email, batch, active FROM users WHERE role = 'student'
                                AND (:c IS NULL OR batch = :c) ORDER BY batch, name""", c=args.cohort)
            for u in rows:
                print("%-12s %-14s %-28s %-30s %s" % (u["batch"] or "", u["student_id"] or "", u["name"], u["email"] or "",
                                                     "" if u["active"] else "(inactive)"))
            print("%d students" % len(rows))


if __name__ == "__main__":
    main()
