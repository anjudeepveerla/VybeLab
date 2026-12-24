"""Grade scale, CSV parsing, notebook checks, login hashes, names, and the sheet reader against the original."""
import importlib.util
import json
from pathlib import Path

import pytest

from app.errors import ApiError
from app.services import sheet_reader
from app.services.csv_io import csv_cell, parse_csv
from app.services.grading import MINUS, grade_letter, tidy
from app.services.notebook import inspect_notebook, notebook_for_review, warnings_of
from app.services.users import check_login_id, cohort_code, first_name, hash_login_id, hash_password, short_name

ROOT = Path(__file__).resolve().parents[3]
LEGACY = ROOT / "legacy"


@pytest.mark.parametrize("pct,letter", [(100, "A+"), (97, "A+"), (96.99, "A"), (93, "A"), (92.9, "A" + MINUS), (90, "A" + MINUS),
                                        (89.9, "B"), (80, "B"), (79.9, "C"), (70, "C"), (69, "D"), (60, "D"), (59.99, "F"), (0, "F")])
def test_grade_scale(pct, letter):
    assert grade_letter(pct) == letter


def test_tidy():
    assert tidy(28.0) == 28 and isinstance(tidy(28.0), int) and tidy(2.5) == 2.5 and tidy(None) is None


def test_parse_csv_header_and_aliases():
    rows = parse_csv("﻿Student Name,E-mail,Login ID,Pwd\nAsha Rao,a@x.io,asha,pw12\n\n")
    assert rows == [(2, {"name": "Asha Rao", "email": "a@x.io", "username": "asha", "password": "pw12"})]


def test_parse_csv_no_header():
    rows = parse_csv("Asha Rao,,asha\nRavi Kumar")
    assert rows[0] == (1, {"name": "Asha Rao", "email": "", "username": "asha", "password": ""})
    assert rows[1][1]["name"] == "Ravi Kumar"


def test_parse_csv_empty():
    with pytest.raises(ApiError):
        parse_csv(" \n,,\n")


def test_csv_cell_formula_guard():
    assert csv_cell("=SUM(A1)") == "'=SUM(A1)" and csv_cell("-1") == "'-1" and csv_cell("Asha") == "Asha" and csv_cell(None) == ""


def test_inspect_notebook():
    nb = {"cells": [
        {"cell_type": "markdown", "source": "# Day 1"},
        {"cell_type": "code", "source": ["# says hi\n", "print('hi')"], "execution_count": 1, "outputs": []},
        {"cell_type": "code", "source": "x", "execution_count": None,
         "outputs": [{"output_type": "error", "ename": "NameError"}]},
        {"cell_type": "code", "source": "   ", "outputs": []},
    ]}
    c = inspect_notebook(nb, "Day1_Practice_Asha.ipynb", "Day1_Practice_", 3)
    assert c == {"code_cells": 2, "markdown_cells": 1, "not_run": 1, "error_cells": [2], "comment_lines": 1,
                 "name_ok": True, "expected_cells": 3}
    assert warnings_of(c) == 4   # not run, error, too few cells, too few comments
    assert inspect_notebook(nb, "Day1_Practice_.ipynb", "Day1_Practice_", 1)["name_ok"] is False


def test_review_view_drops_unsafe_output():
    nb = {"cells": [{"cell_type": "code", "source": "x", "execution_count": 1, "outputs": [
        {"output_type": "display_data", "data": {"text/html": "<script>alert(1)</script>", "text/plain": "x",
                                                 "image/png": "iVBORw0KGgo=", "image/svg+xml": "<svg onload=alert(1)>"}}]}]}
    out = notebook_for_review(json.dumps(nb).encode())[0]["outputs"][0]
    assert out == {"type": "data", "text": "x", "image": "data:image/png;base64,iVBORw0KGgo="}


def test_hashes():
    h = hash_login_id("VM-K7Q2-M9XD")
    assert check_login_id("vmk7q2m9xd", h) and not check_login_id("VM-K7Q2-M9XE", h)
    p = hash_password("Secret Pw")
    assert check_login_id("Secret Pw", p) and not check_login_id("secret pw", p)
    assert not check_login_id("x", "garbage")


def test_hashes_match_the_original_server():
    """Accounts made by the first VybeLab (db.py) still log in."""
    spec = importlib.util.spec_from_file_location("old_db", LEGACY / "db.py")
    if not spec or not (LEGACY / "db.py").exists():
        pytest.skip("the original db.py isn't in this checkout")
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    assert check_login_id("B01-001", old.hash_login_id("B01-001"))
    assert check_login_id("my Pass", old.hash_password("my Pass"))


def test_names():
    assert cohort_code("Cohort 4") == "C4" and cohort_code("Batch 01") == "B01" and cohort_code("Morning") == "MORN"
    assert first_name("asha rao") == "Asha" and first_name("") == "YourName"
    assert short_name("Asha Lakshmi Rao") == "Asha R." and short_name("") == "Student"


def worksheets():
    for folder in (ROOT / "frontend" / "public" / "worksheets", ROOT / "static" / "worksheets"):
        files = sorted(folder.glob("*.docx")) if folder.is_dir() else []
        if files:
            return files
    return []


@pytest.mark.parametrize("path", worksheets(), ids=lambda p: p.name)
def test_sheet_reader_matches_original(path):
    """The ported reader gives exactly what the original sheet_reader.py gives for the real day sheets."""
    if not (LEGACY / "sheet_reader.py").exists():
        pytest.skip("the original sheet_reader.py isn't in this checkout")
    spec = importlib.util.spec_from_file_location("old_sheet_reader", LEGACY / "sheet_reader.py")
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    data = path.read_bytes()
    new = sheet_reader.parse(path.name, data)
    assert new == old.parse(path.name, data)
    assert new["questions"] and new["day"]
