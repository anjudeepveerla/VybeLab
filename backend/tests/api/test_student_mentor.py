"""Student and mentor flows, permissions and strict mode, over HTTP."""
import base64
import json

from conftest import notebook, upload


def aid_of(w):
    return w["assignment"]["id"]


def test_auth_and_me(new_client, world):
    w = world()
    me = w["a"].get("/api/me").json()["user"]
    assert me["role"] == "student" and me["batch"] == w["cohort"]["name"] and me["first_name"] == "Asha"
    c = new_client()
    assert c.get("/api/me").json() == {"user": None}
    r = c.post("/api/login", {"username": "nobody-" + w["tag"], "password": "x"})
    assert r.status_code == 401 and r.json()["error"].startswith("That username and password don't match")
    # a student can't log in on the mentor page with the same password
    r = c.post("/api/login", {"username": "a" + w["tag"], "password": "pass1234", "role": "mentor"})
    assert r.status_code == 401
    # usernames ignore case
    assert c.post("/api/login", {"username": "A" + w["tag"].upper(), "password": "pass1234"}).status_code == 200
    assert c.post("/api/logout").status_code == 200
    assert c.get("/api/assignments").status_code == 401


def test_write_needs_header(new_client):
    c = new_client()
    r = c.c.post("/api/login", json={"username": "x", "password": "y"})
    assert r.status_code == 403 and r.json() == {"error": "Request blocked."}
    r = c.post("/api/login", {"username": "x", "password": "y"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_roles(world, admin):
    w = world()
    for path in ("/api/mentor/overview", "/api/mentor/submissions", "/api/admin/overview", "/api/admin/students"):
        assert w["a"].get(path).status_code == 403, path
    assert w["a"].post("/api/mentor/unlock", {"user_id": 1, "assignment_id": "x"}).status_code == 403
    assert w["a"].post("/api/admin/cohorts", {"name": "Nope"}).status_code == 403
    assert w["mentor"].get("/api/admin/overview").status_code == 403          # mentors can't open the admin panel
    assert admin.get("/api/mentor/overview").status_code == 200               # the admin can open the mentor tools
    assert w["mentor"].get("/api/assignments").status_code == 403             # the student API is for students


def test_cohort_visibility(world):
    w1, w2 = world(), world()
    ids = [a["id"] for a in w1["a"].get("/api/assignments").json()["assignments"]]
    assert aid_of(w1) in ids and aid_of(w2) not in ids
    assert w1["a"].get("/api/assignments/" + aid_of(w2)).status_code == 404


def test_submit_grade_flow(world):
    w = world()
    a, mentor, aid = w["a"], w["mentor"], aid_of(w)
    detail = a.get("/api/assignments/" + aid).json()
    assert detail["questions"][0]["title"] == "Print" and detail["integrity"]["leaves"] == 0
    assert detail["expected_filename"].endswith("Asha.ipynb")

    r = a.post(f"/api/assignments/{aid}/submissions", upload(notebook(), filename=detail["expected_filename"], source="upload"))
    assert r.status_code == 201, r.text
    sub = r.json()["submission"]
    assert sub["version"] == 1 and sub["status"] == "submitted" and sub["checks"]["code_cells"] == 2
    assert sub["checks"]["name_ok"] is True

    # the mentor sends it back
    q = mentor.get("/api/mentor/submissions?status=submitted").json()["submissions"]
    assert any(s["id"] == sub["id"] for s in q)
    view = mentor.get(f"/api/mentor/submissions/{sub['id']}").json()
    assert view["notebook"][0]["outputs"][0]["text"] == "0\n"
    assert mentor.post(f"/api/mentor/submissions/{sub['id']}/review", {"action": "return"}).status_code == 400
    r = mentor.post(f"/api/mentor/submissions/{sub['id']}/review", {"action": "return", "feedback": "Add comments"})
    assert r.json()["submission"]["status"] == "returned"

    # resubmitting replaces it and keeps what was asked
    r = a.post(f"/api/assignments/{aid}/submissions", upload(notebook(), source="upload"))
    sub2 = r.json()["submission"]
    assert sub2["version"] == 2 and sub2["checks"]["changes_asked"] == "Add comments"
    assert mentor.get(f"/api/mentor/submissions/{sub['id']}").status_code == 404
    assert len(a.get("/api/assignments/" + aid).json()["submissions"]) == 1

    # grading checks the marks
    bad = mentor.post(f"/api/mentor/submissions/{sub2['id']}/review", {"action": "grade", "marks": [{"n": 1, "marks": 9}]})
    assert bad.status_code == 400 and "Q1 marks must be between 0 and 5" in bad.json()["error"]
    r = mentor.post(f"/api/mentor/submissions/{sub2['id']}/review",
                    {"action": "grade", "feedback": "Good", "marks": [{"n": 1, "marks": 5, "bonus": 1}, {"n": 2, "marks": 4}]})
    g = r.json()["submission"]
    assert g["status"] == "graded" and g["score"] == 10 and g["grade"] == "A+"   # 10/10 with the bonus
    assert g["marks"] == [{"n": 1, "marks": 5, "bonus": 1}, {"n": 2, "marks": 4, "bonus": 0}]

    # once graded: no resubmit, no delete
    assert a.post(f"/api/assignments/{aid}/submissions", upload(notebook(), source="upload")).status_code == 409
    assert a.post(f"/api/submissions/{g['id']}/delete").status_code == 409

    # the student sees the grade and a rank
    lst = a.get("/api/assignments").json()
    assert lst["rank"] == 1 and lst["grade"] == "A+"
    row = next(x for x in lst["assignments"] if x["id"] == aid)
    assert row["latest"]["status"] == "graded"

    # leaderboards and the grades file
    board = mentor.get("/api/mentor/leaderboard?batch=" + w["cohort"]["name"]).json()["rows"]
    assert board[0]["name"].startswith("Asha") and board[0]["score"] == 100.0
    assert any(r["name"].startswith("Asha") for r in w["b"].get("/api/leaderboard").json()["all"])
    csv = mentor.get("/api/mentor/grades.csv?cohort=" + w["cohort"]["name"])
    assert csv.status_code == 200 and "text/csv" in csv.headers["content-type"] and "Asha" in csv.text


def test_students_cant_see_each_other(world):
    w = world()
    a, b, aid = w["a"], w["b"], aid_of(w)
    sub = a.post(f"/api/assignments/{aid}/submissions", upload(notebook(), source="upload")).json()["submission"]
    a.post(f"/api/assignments/{aid}/draft", {"cells": [{"code": "print('mine')"}]})
    assert b.get(f"/api/submissions/{sub['id']}/file").status_code == 404
    assert b.post(f"/api/submissions/{sub['id']}/delete").status_code == 404
    assert b.get(f"/api/assignments/{aid}/draft").json()["cells"] is None
    f = a.get(f"/api/submissions/{sub['id']}/file")
    assert f.status_code == 200 and json.loads(f.content)["cells"]
    assert w["mentor"].get(f"/api/mentor/submissions/{sub['id']}/file").status_code == 200


def test_upload_checks(world):
    w = world()
    a, aid = w["a"], aid_of(w)
    assert a.post(f"/api/assignments/{aid}/submissions", upload(notebook(), filename="x.py")).status_code == 400
    assert a.post(f"/api/assignments/{aid}/submissions", upload(b"not json")).status_code == 400
    assert a.post(f"/api/assignments/{aid}/submissions", upload({"no": "cells"})).status_code == 400
    bad = {"filename": "a.ipynb", "content": "%%%not base64"}
    assert a.post(f"/api/assignments/{aid}/submissions", bad).status_code == 400


def test_delete_before_grading(world):
    w = world()
    a, aid = w["a"], aid_of(w)
    sub = a.post(f"/api/assignments/{aid}/submissions", upload(notebook(), source="upload")).json()["submission"]
    assert a.post(f"/api/submissions/{sub['id']}/delete").json() == {"ok": True}
    assert a.get(f"/api/assignments/{aid}").json()["latest"] is None


def test_drafts(world):
    w = world()
    a, aid = w["a"], aid_of(w)
    assert a.get(f"/api/assignments/{aid}/draft").json() == {"cells": None, "updated_at": None}
    r = a.post(f"/api/assignments/{aid}/draft", {"cells": [{"n": 1, "code": "x = 1"}]})
    assert r.json()["ok"] is True
    again = a.post(f"/api/assignments/{aid}/draft", {"cells": [{"n": 1, "code": "x = 1"}]})
    assert again.json()["updated_at"] == r.json()["updated_at"]          # unchanged: not written again
    assert a.get(f"/api/assignments/{aid}/draft").json()["cells"] == [{"n": 1, "code": "x = 1"}]
    assert a.post(f"/api/assignments/{aid}/draft", {"cells": "nope"}).status_code == 400
    big = {"cells": [{"code": "x" * 600_000}]}
    assert a.post(f"/api/assignments/{aid}/draft", big).status_code == 413


def test_strict_mode(world):
    w = world(strict=True)
    a, mentor, aid = w["a"], w["mentor"], aid_of(w)
    # uploads are refused; the editor is required
    r = a.post(f"/api/assignments/{aid}/submissions", upload(notebook(), source="upload"))
    assert r.status_code == 400 and "code editor" in r.json()["error"]
    assert a.post(f"/api/assignments/{aid}/integrity", {"kind": "paste"}).json()["pastes"] == 1
    for n in (1, 2):
        assert a.post(f"/api/assignments/{aid}/integrity", {"kind": "leave"}).json() == \
            {"leaves": n, "pastes": 1, "locked": False, "locked_at": None, "unlocks": 0, "limit": 3}
    third = a.post(f"/api/assignments/{aid}/integrity", {"kind": "leave"}).json()
    assert third["locked"] is True and third["leaves"] == 3
    # locked: no drafts, no submits
    assert a.post(f"/api/assignments/{aid}/draft", {"cells": []}).status_code == 423
    assert a.post(f"/api/assignments/{aid}/submissions", upload(notebook())).status_code == 423
    over = mentor.get("/api/mentor/overview?cohort=" + w["cohort"]["name"]).json()
    me = [x for x in over["locked"] if x["assignment_id"] == aid]
    assert me and me[0]["leaves"] == 3 and me[0]["pastes"] == 1
    # the mentor unlocks: warnings reset, history kept
    u = mentor.post("/api/mentor/unlock", {"user_id": me[0]["user_id"], "assignment_id": aid}).json()
    assert u == {"leaves": 0, "pastes": 1, "locked": False, "locked_at": None, "unlocks": 1, "limit": 3}
    r = a.post(f"/api/assignments/{aid}/submissions", upload(notebook()))
    assert r.status_code == 201 and r.json()["submission"]["checks"]["source"] == "editor"
    item = next(s for s in mentor.get("/api/mentor/submissions").json()["submissions"] if s["assignment_id"] == aid)
    assert item["editor"] is True and item["pastes"] == 1 and item["locked"] is False


def test_integrity_needs_strict(world):
    w = world(strict=False)
    assert w["a"].post(f"/api/assignments/{aid_of(w)}/integrity", {"kind": "leave"}).status_code == 400


def test_assignment_editor(world):
    w = world()
    m = w["mentor"]
    r = m.post("/api/mentor/assignments", {"day": 7, "title": "", "questions": []})
    assert r.status_code == 400 and r.json()["error"] == "Give the assignment a title."
    r = m.post("/api/mentor/assignments", {"day": 7, "title": "T", "questions": [{"title": "Q", "marks": 0}]})
    assert r.json()["error"] == "Question 1 needs marks above 0."
    r = m.post("/api/mentor/assignments", {"day": 7, "title": "Later", "questions": [{"title": "Q", "marks": 2.5}],
                                           "published": True, "publish_at": "2099-01-01T09:00:00+05:30",
                                           "due_at": "2099-01-02T10:00", "cohort": w["cohort"]["name"]})
    a = r.json()
    assert a["total"] == 2.5 and a["publish_at"] == "2099-01-01T03:30:00+00:00" and a["strict"] is True
    assert a["due_at"] == "2099-01-02T10:00:00+00:00" and a["file_prefix"] == "Day7_Practice_"
    # scheduled: students can't see it yet
    assert w["a"].get("/api/assignments/" + a["id"]).status_code == 404
    r = m.post("/api/mentor/assignments/" + a["id"], {**a, "title": "Now", "publish_at": None})
    assert r.json()["title"] == "Now"
    assert w["a"].get("/api/assignments/" + a["id"]).status_code == 200
    # worksheet upload is served back
    content = base64.b64encode(b"# Day 7\n").decode()
    r = m.post(f"/api/mentor/assignments/{a['id']}/worksheet", {"filename": "sheet.md", "content": content})
    url = r.json()["worksheet_url"]
    got = w["a"].get(url)
    assert got.status_code == 200 and got.content == b"# Day 7\n"


def test_sheet_reader_route(world):
    m = world()["mentor"]
    text = "# Day 9: Loops\n\nQuestion 1: Count (5 marks)\nCount to ten.\n\nQuestion 2: Sum (3 marks)\nAdd them.\n"
    r = m.post("/api/mentor/sheet", {"filename": "day9.md", "content": base64.b64encode(text.encode()).decode()})
    out = r.json()
    assert r.status_code == 200 and out["day"] == 9 and [q["marks"] for q in out["questions"]] == [5, 3]
    r = m.post("/api/mentor/sheet", {"filename": "day9.pdf", "content": base64.b64encode(b"%PDF").decode()})
    assert r.status_code == 400 and "PDF" in r.json()["error"]


def test_mentor_students_and_reset(world, new_client):
    w = world()
    m = w["mentor"]
    rows = m.get("/api/mentor/students?cohort=" + w["cohort"]["name"]).json()["students"]
    assert len(rows) == 2
    sid = rows[0]["id"]
    r = m.post(f"/api/mentor/students/{sid}/reset").json()
    assert len(r["login_id"]) == 9                     # e.g. K7Q2-M9XD
    assert new_client().post("/api/login", {"username": r["username"], "password": r["login_id"].lower()}).status_code == 200
    assert m.post(f"/api/mentor/students/{sid}/active", {"active": False}).json() == {"ok": True, "active": False}
    assert new_client().post("/api/login", {"username": r["username"], "password": r["login_id"]}).status_code == 401
    added = m.post("/api/mentor/students", {"name": "New Kid", "batch": w["cohort"]["name"]})
    assert added.status_code == 201 and added.json()["username"].startswith(w["cohort"]["code"] + "-")
