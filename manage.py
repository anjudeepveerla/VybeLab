#!/usr/bin/env python3
"""VybeLab admin commands: issue student logins and list submissions.

  python3 manage.py add-mentor "Priya Shah" priya@example.com
  python3 manage.py add-student "Asha Rao" asha@example.com --batch "Batch 01"
  python3 manage.py import-students students.csv        (columns: name,email,batch)
  python3 manage.py reset-login asha@example.com
  python3 manage.py deactivate asha@example.com
  python3 manage.py list-students
  python3 manage.py list-submissions [--assignment day-1]

Every new or reset login ID is printed once and appended to data/issued_logins.csv,
so you can send it to the student or mentor. Keep that file private: it holds working logins.
"""
import argparse
import csv
import sys

import db


def add_student(con, name, email, batch):
    return db.add_user(con, name, email, batch, role="student")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add-mentor"); p.add_argument("name"); p.add_argument("email")
    p = sub.add_parser("add-student"); p.add_argument("name"); p.add_argument("email"); p.add_argument("--batch")
    p = sub.add_parser("import-students"); p.add_argument("csv_file")
    p = sub.add_parser("reset-login"); p.add_argument("email")
    p = sub.add_parser("deactivate"); p.add_argument("email")
    sub.add_parser("list-students")
    p = sub.add_parser("list-submissions"); p.add_argument("--assignment")
    args = ap.parse_args()

    con = db.init()
    if args.cmd in ("add-student", "add-mentor"):
        role = "mentor" if args.cmd == "add-mentor" else "student"
        try:
            row = db.add_user(con, args.name, args.email, getattr(args, "batch", None), role=role)
        except ValueError as e:
            sys.exit(str(e))
        con.commit(); db.record_issued([row])
        print("Created %s %s <%s>  login ID: %s" % (role, row[0], row[1], row[3]))
    elif args.cmd == "import-students":
        issued, problems = [], []
        with open(args.csv_file, newline="", encoding="utf-8-sig") as f:
            for i, r in enumerate(csv.DictReader(f), start=2):
                try:
                    issued.append(add_student(con, r.get("name"), r.get("email"), r.get("batch")))
                except ValueError as e:
                    problems.append("line %d: %s" % (i, e))
        con.commit(); db.record_issued(issued)
        print("Created %d students. Login IDs were added to %s" % (len(issued), db.ISSUED_FILE))
        for p in problems:
            print("  skipped", p)
    elif args.cmd == "reset-login":
        email = db.normalize_email(args.email)
        u = con.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not u:
            sys.exit("No user with email %s" % email)
        row = db.reset_login(con, u)
        con.commit(); db.record_issued([row])
        print("New login ID for %s: %s  (old ID and sessions no longer work)" % (u["email"], row[3]))
    elif args.cmd == "deactivate":
        email = db.normalize_email(args.email)
        n = con.execute("UPDATE users SET active = 0 WHERE email = ?", (email,)).rowcount
        con.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE email = ?)", (email,))
        con.commit()
        print("Deactivated %s" % email if n else "No user with email %s" % email)
    elif args.cmd == "list-students":
        for u in con.execute("SELECT * FROM users ORDER BY role DESC, batch, name"):
            print("%-8s %-26s %-34s %-12s %s" % (u["role"], u["name"], u["email"], u["batch"] or "-",
                                                 "active" if u["active"] else "inactive"))
    elif args.cmd == "list-submissions":
        q = """SELECT s.*, u.name, u.email FROM submissions s JOIN users u ON u.id = s.user_id
               WHERE (? IS NULL OR s.assignment_id = ?) ORDER BY s.submitted_at DESC"""
        for s in con.execute(q, (args.assignment, args.assignment)):
            print("%-8s v%-2d %-20s %-24s %-30s %s" % (s["assignment_id"], s["version"], s["submitted_at"], s["name"],
                                                     s["filename"], s["status"]))


if __name__ == "__main__":
    main()
