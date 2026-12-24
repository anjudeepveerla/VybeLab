"""Admin panel API over HTTP."""
from conftest import ADMIN_PASS, ADMIN_USER, notebook, uid, upload


def test_overview(admin):
    out = admin.get("/api/admin/overview").json()
    assert {"kpis", "daily", "grades", "cohorts", "mentors", "top", "attention", "activity", "first_password"} <= set(out)
    assert len(out["daily"]["submitted"]) == 30 and out["first_password"] is True


def test_cohort_lifecycle_and_import(admin, new_client):
    tag = uid()
    r = admin.post("/api/admin/cohorts", {"name": "Morning " + tag})
    assert r.status_code == 201
    c = r.json()
    assert admin.post("/api/admin/cohorts", {"name": "morning " + tag}).status_code == 400   # names ignore case
    csv = ("Full Name,Email,Username,Password\n"
           f"Meena Iyer,meena{tag}@example.com,meena{tag},secret12\n"
           f"Arjun Das,,,\n"
           f",nobody{tag}@example.com,,\n"
           f"Short Pw,,short{tag},abc\n")
    out = admin.post(f"/api/admin/cohorts/{c['id']}/import", {"csv": csv}).json()
    assert [x["name"] for x in out["created"]] == ["Meena Iyer", "Arjun Das"]
    made = out["created"][1]
    assert made["made_password"] and made["made_username"] and made["username"].startswith(c["code"] + "-")
    assert [p["line"] for p in out["problems"]] == [4, 5]
    assert new_client().post("/api/login", {"username": made["username"], "password": made["password"]}).status_code == 200
    assert new_client().post("/api/login", {"username": f"meena{tag}@example.com", "password": "secret12"}).status_code == 200

    detail = admin.get(f"/api/admin/cohorts/{c['id']}").json()
    assert detail["cohort"]["students"] == 2 and len(detail["students"]) == 2

    r = admin.post(f"/api/admin/cohorts/{c['id']}/rename", {"name": "Evening " + tag}).json()
    assert r["name"] == "Evening " + tag
    students = admin.get("/api/admin/students?cohort=Evening " + tag).json()["students"]
    assert {s["cohort"] for s in students} == {"Evening " + tag}

    assert admin.post(f"/api/admin/cohorts/{c['id']}/delete", {"confirm": "wrong"}).status_code == 400
    gone = admin.post(f"/api/admin/cohorts/{c['id']}/delete", {"confirm": "evening " + tag}).json()
    assert gone["ok"] and gone["students"] == 2 and gone["backup"].startswith("cohort backup #")
    assert admin.get(f"/api/admin/cohorts/{c['id']}").status_code == 404
    assert new_client().c.post("/api/login", json={"username": made["username"], "password": made["password"]},
                               headers={"X-VybeLab": "1"}).status_code == 401


def test_student_actions(admin, new_client, world):
    w = world()
    sid = next(s for s in admin.get("/api/admin/students").json()["students"] if s["username"] == "a" + w["tag"])["id"]
    r = admin.post(f"/api/admin/students/{sid}/password", {"password": "newpass99"}).json()
    assert r["password"] == "newpass99"
    assert new_client().post("/api/login", {"username": "a" + w["tag"], "password": "newpass99"}).status_code == 200
    other = admin.post("/api/admin/cohorts", {"name": "Other " + w["tag"]}).json()
    assert admin.post(f"/api/admin/students/{sid}/move", {"cohort": other["name"]}).json()["cohort"] == other["name"]
    assert admin.post(f"/api/admin/students/{sid}/delete", {"confirm": "nope"}).status_code == 400
    assert admin.post(f"/api/admin/students/{sid}/delete", {"confirm": "a" + w["tag"]}).json() == {"ok": True}
    assert admin.post(f"/api/admin/students/{sid}/active", {"active": True}).status_code == 404


def test_mentors(admin, new_client):
    tag = uid()
    m = admin.post("/api/admin/mentors", {"name": "Priya " + tag, "email": f"priya{tag}@example.com"})
    assert m.status_code == 201 and m.json()["password"].startswith("VM-")
    assert admin.post("/api/admin/mentors", {"name": "Dup", "email": f"PRIYA{tag}@example.com"}).status_code == 400
    mid = next(x for x in admin.get("/api/admin/mentors").json()["mentors"] if x["email"] == f"priya{tag}@example.com")["id"]
    new = admin.post(f"/api/admin/mentors/{mid}/password").json()["password"]
    assert new_client().post("/api/login", {"email": f"priya{tag}@example.com", "password": new.replace("-", "").lower(),
                                            "role": "mentor"}).status_code == 200
    assert admin.get(f"/api/admin/mentors/{mid}").json()["mentor"]["email"] == f"priya{tag}@example.com"
    assert admin.post(f"/api/admin/mentors/{mid}/active", {"active": False}).json()["active"] is False


def test_exports_and_activity(admin, world):
    w = world()
    w["a"].post(f"/api/assignments/{w['assignment']['id']}/submissions", upload(notebook(), source="upload"))
    for kind in ("students", "cohorts", "mentors", "assignments", "activity"):
        r = admin.get(f"/api/admin/export/{kind}.csv")
        assert r.status_code == 200 and r.content.startswith(b"\xef\xbb\xbf"), kind
    assert admin.get("/api/admin/export/secrets.csv").status_code == 404
    assert admin.get("/api/admin/assignments").json()["assignments"]
    acts = admin.get("/api/admin/activity").json()["activity"]
    assert any(a["kind"] == "assignment_created" for a in acts)
    assert not any(a["kind"] == "login" and a["role"] == "student" for a in acts)   # student logins are left out


def test_change_password_last(admin, new_client):
    """Runs late on purpose: it changes the admin password, then puts it back."""
    assert admin.post("/api/admin/password", {"current": "wrong", "new": "whatever123"}).status_code == 400
    assert admin.post("/api/admin/password", {"current": ADMIN_PASS, "new": "short"}).status_code == 400
    assert admin.post("/api/admin/password", {"current": ADMIN_PASS, "new": "a-new-admin-pass"}).json() == {"ok": True}
    c = new_client().login(ADMIN_USER, "a-new-admin-pass", "admin")
    assert c.get("/api/admin/overview").json()["first_password"] is False
    c.post("/api/admin/password", {"current": "a-new-admin-pass", "new": ADMIN_PASS})
