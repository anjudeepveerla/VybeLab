"""Test setup.

By default the API tests run the app in-process against a fresh SQLite file.
Set API_BASE_URL (and ADMIN_USERNAME / ADMIN_PASSWORD) to run the same API tests against any running backend,
for example the future Node.js port:  API_BASE_URL=http://127.0.0.1:3000 uv run pytest backend/tests/api
"""
import base64
import json
import os
import tempfile
import uuid
from pathlib import Path

import httpx
import pytest

BASE_URL = os.environ.get("API_BASE_URL", "").rstrip("/")
ADMIN_USER = os.environ.get("ADMIN_USERNAME", "vadmb")
ADMIN_PASS = os.environ.get("ADMIN_PASSWORD", "test-admin-password")

if not BASE_URL:
    _tmp = Path(tempfile.mkdtemp(prefix="vybelab-test-"))
    os.environ["DATABASE_URL"] = "sqlite:///" + (_tmp / "test.db").as_posix()
    os.environ["VYBELAB_ADMIN_PASSWORD"] = ADMIN_PASS
    os.environ["VYBELAB_ADMIN_USERNAME"] = ADMIN_USER
    os.environ["ENV"] = "test"
    os.environ["LEADERBOARD_CACHE_SECONDS"] = "0"


@pytest.fixture(scope="session")
def app():
    if BASE_URL:
        yield None
        return
    from app import bootstrap
    from app.config import settings
    from app.db import reset_engine
    settings.cache_clear()
    reset_engine()
    from app.main import app as fastapi_app
    bootstrap.init()
    yield fastapi_app


class Api:
    """One browser: its own cookies. Writes send the X-VybeLab header like the pages do."""

    def __init__(self, app):
        if app is None:
            self.c = httpx.Client(base_url=BASE_URL, timeout=30)
        else:
            from fastapi.testclient import TestClient
            self.c = TestClient(app)

    def get(self, path, **kw):
        return self.c.get(path, **kw)

    def post(self, path, body=None, headers=None, **kw):
        h = {"X-VybeLab": "1"}
        h.update(headers or {})
        return self.c.post(path, json=body if body is not None else {}, headers=h, **kw)

    def login(self, username, password, role="student"):
        r = self.post("/api/login", {"username": username, "password": password, "role": role})
        assert r.status_code == 200, r.text
        return self


@pytest.fixture
def new_client(app):
    return lambda: Api(app)


@pytest.fixture
def admin(app):
    return Api(app).login(ADMIN_USER, ADMIN_PASS, "admin")


def uid() -> str:
    return uuid.uuid4().hex[:8]


@pytest.fixture
def world(app, admin):
    """A fresh cohort with two students, a mentor and a Day assignment of 2 questions (strict off unless asked)."""
    def make(strict=False, questions=None):
        tag = uid()
        cohort = admin.post("/api/admin/cohorts", {"name": "Cohort " + tag}).json()
        s1 = admin.post(f"/api/admin/cohorts/{cohort['id']}/students", {"name": "Asha " + tag, "username": "a" + tag, "password": "pass1234"}).json()
        s2 = admin.post(f"/api/admin/cohorts/{cohort['id']}/students", {"name": "Ravi " + tag, "username": "r" + tag, "password": "pass1234"}).json()
        m = admin.post("/api/admin/mentors", {"name": "Mentor " + tag, "email": f"m{tag}@example.com"}).json()
        mentor = Api(app).login(m["email"], m["password"], "mentor")
        qs = questions or [{"title": "Print", "marks": 5, "bonus": 1, "text": "Print things"},
                           {"title": "Loops", "marks": 5, "bonus": 0, "text": "Loop things"}]
        day = int(tag, 16) % 900 + 50
        a = mentor.post("/api/mentor/assignments", {"day": day, "title": "Practice " + tag, "questions": qs,
                                                     "strict": strict, "cohort": cohort["name"]})
        assert a.status_code == 200, a.text
        return {"tag": tag, "cohort": cohort, "mentor": mentor, "mentor_email": m["email"],
                "a": Api(app).login(s1["username"], "pass1234"), "b": Api(app).login(s2["username"], "pass1234"),
                "assignment": a.json()}
    return make


def notebook(cells=2, comment=True, error=False) -> dict:
    out = []
    for i in range(cells):
        src = ("# question %d\n" % (i + 1) if comment else "") + "print(%d)" % i
        outputs = [{"output_type": "error", "ename": "NameError", "evalue": "x", "traceback": []}] if error and i == 0 else \
                  [{"output_type": "stream", "name": "stdout", "text": ["%d\n" % i]}]
        out.append({"cell_type": "code", "execution_count": i + 1, "source": src, "outputs": outputs, "metadata": {}})
    return {"cells": out, "metadata": {}, "nbformat": 4, "nbformat_minor": 5}


def upload(nb: dict | bytes, filename="Day1_Practice_Asha.ipynb", source="editor") -> dict:
    raw = nb if isinstance(nb, bytes) else json.dumps(nb).encode()
    return {"filename": filename, "content": base64.b64encode(raw).decode(), "source": source}
