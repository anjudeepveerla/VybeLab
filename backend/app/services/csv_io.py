"""CSV import of students and CSV downloads."""
import csv
import io
from datetime import datetime

from fastapi.responses import Response

from ..errors import ApiError

MAX_IMPORT_ROWS = 2000

HEADER_ALIASES = {
    "name": ("name", "full name", "fullname", "student name", "student"),
    "email": ("email", "e-mail", "mail", "email address", "email id"),
    "username": ("username", "user name", "user", "login", "login id", "student id", "id", "userid", "user id"),
    "password": ("password", "pass", "pwd", "passcode"),
}


def parse_csv(text: str) -> list[tuple[int, dict]]:
    """Rows of (line number, {name, email, username, password}). A header row is optional
    (without one the columns are name, email, username, password)."""
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        raise ApiError(400, "That file has no rows.")
    head = [c.strip().lower() for c in rows[0]]
    cols: dict[str, int] = {}
    for key, names in HEADER_ALIASES.items():
        for i, c in enumerate(head):
            if c in names and key not in cols:
                cols[key] = i
    if "name" in cols:
        body, first_line = rows[1:], 2
    else:
        cols, body, first_line = {"name": 0, "email": 1, "username": 2, "password": 3}, rows, 1
    if len(body) > MAX_IMPORT_ROWS:
        raise ApiError(400, "That file has %d rows. Upload at most %d at a time." % (len(body), MAX_IMPORT_ROWS))
    get = lambda r, k: r[cols[k]].strip() if k in cols and cols[k] < len(r) else ""
    return [(first_line + i, {k: get(r, k) for k in ("name", "email", "username", "password")}) for i, r in enumerate(body)]


def csv_cell(v) -> str:
    """Stop a spreadsheet from running a cell as a formula."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def csv_response(header: list, rows: list[list], filename: str) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow([csv_cell(v) for v in r])
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="%s"' % filename, "Cache-Control": "no-store"})


def stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d")
