"""The built frontend is served by FastAPI in production: each URL gets the right page."""
import pytest

from conftest import BASE_URL


def test_page_routes(new_client):
    from pathlib import Path
    if not BASE_URL and not (Path(__file__).resolve().parents[3] / "frontend" / "dist" / "portal.html").exists():
        pytest.skip("frontend isn't built (npm run build)")
    c = new_client()
    for path, entry in [("/", "index"), ("/login", "portal"), ("/portal", "portal"), ("/mentor", "mentor"),
                        ("/mentor/login", "mentor"), ("/admin", "admin"), ("/admin/login", "admin")]:
        r = c.get(path)
        assert r.status_code == 200 and "text/html" in r.headers["content-type"], path
        assert f"/assets/{entry}-" in r.text, path
    assert "wasm-unsafe-eval" in c.get("/login").headers["content-security-policy"]
    assert c.get("/pyodide/pyodide.asm.wasm").headers["content-type"] == "application/wasm"
    assert c.get("/worksheets/day-1-worksheet.docx").status_code == 200
    assert c.get("/../backend/app/main.py").status_code == 404
