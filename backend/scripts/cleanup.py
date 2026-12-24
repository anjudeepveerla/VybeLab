"""Housekeeping, meant for a cron job (no background workers on the host):
delete expired sessions and login failures older than a day.

    uv run python backend/scripts/cleanup.py
"""
import time

import _path  # noqa: F401

from app.db import engine, run


def main() -> None:
    now = time.time()
    with engine().begin() as con:
        s = run(con, "DELETE FROM sessions WHERE expires_at < :now", now=now).rowcount
        f = run(con, "DELETE FROM login_failures WHERE at < :cut", cut=now - 86400).rowcount
    print("Removed %d expired sessions and %d old login failures." % (s, f))


if __name__ == "__main__":
    main()
