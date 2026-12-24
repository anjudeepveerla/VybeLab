"""Runs last (file name): too many failed logins for one username lock it out for 10 minutes."""
from conftest import BASE_URL, uid


def test_login_rate_limit(new_client, app):
    c = new_client()
    name = "ghost-" + uid()
    for _ in range(8):
        assert c.post("/api/login", {"username": name, "password": "wrong"}).status_code == 401
    r = c.post("/api/login", {"username": name, "password": "wrong"})
    assert r.status_code == 429 and "Too many attempts" in r.json()["error"]
    # another username from the same address still gets through (a classroom shares one address)
    assert c.post("/api/login", {"username": "other-" + uid(), "password": "wrong"}).status_code == 401
    if not BASE_URL:   # in-process: clear the failures so later test runs aren't blocked
        from app.db import engine, run
        with engine().begin() as con:
            run(con, "DELETE FROM login_failures")
