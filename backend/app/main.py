"""VybeLab API server.

Development:  uv run uvicorn app.main:app --app-dir backend --reload --port 8000   (and `npm run dev` in frontend/)
Production:   build the frontend (npm run build) and FastAPI serves frontend/dist too.
"""
import json
import logging
import mimetypes
import sys
import time
import uuid
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware

from . import bootstrap
from .config import BUNDLED_WORKSHEETS, FRONTEND_DIST, settings
from .db import engine, one
from .errors import ApiError
from .routers import admin, mentor, public, student

mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("font/woff2", ".woff2")

log = logging.getLogger("vybelab")
_handler = logging.StreamHandler(sys.stdout)
_handler.setFormatter(logging.Formatter("%(message)s"))
log.addHandler(_handler)
log.setLevel(logging.INFO)
log.propagate = False

PAGE_ROUTES = {  # the four pages (each its own small React app), as in the first VybeLab
    "/": "index.html", "/index.html": "index.html",
    "/login": "portal.html", "/portal": "portal.html", "/app": "portal.html",
    "/mentor": "mentor.html", "/mentor/login": "mentor.html",
    "/admin": "admin.html", "/admin/login": "admin.html",
}
# Content Security Policy. Outside hosts: the landing page's videos and pictures, and its 3D model file.
MEDIA_HOSTS = "https://d8j0ntlcm91z4.cloudfront.net https://d2ol7oe51mr4n9.cloudfront.net"
CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; "
       "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://images.higgs.ai " + MEDIA_HOSTS + "; "
       "media-src 'self' blob: " + MEDIA_HOSTS + "; font-src 'self' data:; connect-src 'self' blob: https://cdn.jsdelivr.net; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap.init()
    yield
    engine().dispose()


app = FastAPI(title="VybeLab API", version="2.0.0", lifespan=lifespan, docs_url="/api/docs", redoc_url=None,
              openapi_url="/api/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=1024)


# ---------- errors: always {"error": message} ----------

@app.exception_handler(ApiError)
async def api_error(request: Request, exc: ApiError):
    return JSONResponse({"error": exc.msg}, status_code=exc.status, headers={"Cache-Control": "no-store"})


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse({"error": "Bad request."}, status_code=400)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    msg = {404: "Not found.", 405: "Method not allowed."}.get(exc.status_code, str(exc.detail))
    return JSONResponse({"error": msg}, status_code=exc.status_code)


@app.exception_handler(Exception)
async def server_error(request: Request, exc: Exception):
    log.error(json.dumps({"level": "error", "rid": getattr(request.state, "rid", None), "path": request.url.path,
                          "error": type(exc).__name__, "detail": str(exc)[:300]}))
    return JSONResponse({"error": "Something went wrong on the server. Please try again."}, status_code=500)


# ---------- every request: Origin check, headers, one-line JSON log ----------

def origin_allowed(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        return True   # not a browser (or a same-origin GET); writes still need the X-VybeLab header
    o = urlparse(origin)
    allowed = {request.headers.get("host", "").lower()}
    if settings().public_url:
        allowed.add(urlparse(settings().public_url).netloc.lower())
    if not settings().production and (o.hostname or "") in ("localhost", "127.0.0.1", "::1"):
        return True   # development: the Vite dev server (any port) proxies to this server
    return o.netloc.lower() in allowed


@app.middleware("http")
async def guard(request: Request, call_next):
    rid = uuid.uuid4().hex[:12]
    request.state.rid = rid
    start = time.perf_counter()
    if request.method not in ("GET", "HEAD", "OPTIONS") and not origin_allowed(request):
        response = JSONResponse({"error": "Request blocked."}, status_code=403)
    else:
        response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Content-Security-Policy", CSP)
    if settings().secure_cookie:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    # never log bodies, cookies or query strings (they can hold search terms)
    log.info(json.dumps({"rid": rid, "method": request.method, "path": request.url.path, "status": response.status_code,
                         "ms": round((time.perf_counter() - start) * 1000, 1)}))
    return response


app.include_router(public.router)
app.include_router(student.router)
app.include_router(mentor.router)
app.include_router(admin.router)


@app.api_route("/api/{rest:path}", methods=["GET", "POST"], include_in_schema=False)
def api_not_found(rest: str):
    raise ApiError(404, "Not found.")


# ---------- worksheets: uploaded ones from the database, bundled ones from the frontend ----------

@app.api_route("/worksheets/{name}", methods=["GET", "HEAD"], include_in_schema=False)
def worksheet(name: str):
    if "/" in name or "\\" in name or name.startswith("."):
        raise ApiError(404, "Not found.")
    with engine().connect() as con:
        row = one(con, "SELECT content FROM worksheet_files WHERE name = :n", n=name)
    headers = {"Content-Disposition": 'attachment; filename="%s"' % name, "Cache-Control": "no-cache"}
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    if row:
        return Response(bytes(row["content"]), media_type=ctype, headers=headers)
    for folder in (FRONTEND_DIST / "worksheets", BUNDLED_WORKSHEETS):
        f = folder / name
        if f.is_file():
            return FileResponse(f, media_type=ctype, headers=headers)
    raise ApiError(404, "Not found.")


# ---------- the built frontend (production) ----------

NOT_BUILT = """<!DOCTYPE html><meta charset="utf-8"><title>VybeLab: frontend not built</title>
<body style="font:16px/1.6 system-ui;background:#101010;color:#f2ede6;max-width:640px;margin:60px auto;padding:0 20px">
<h1>The VybeLab pages aren't built yet</h1>
<p>This server is the API. For development, open the pages from the Vite dev server instead:</p>
<pre style="background:#222;padding:14px;border-radius:8px">cd frontend
npm install
npm run dev</pre>
<p>then open <a style="color:#ff8a3d" href="http://localhost:5173">http://localhost:5173</a>.</p>
<p>Or build them once (<code>npm run build</code> in <code>frontend/</code>) and reload this page.</p></body>"""

@app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
def frontend(path: str):
    if not (FRONTEND_DIST / "index.html").is_file():
        return HTMLResponse(NOT_BUILT, status_code=503, headers={"Cache-Control": "no-store"})
    route = ("/" + path).rstrip("/") or "/"
    if route in PAGE_ROUTES:
        return FileResponse(FRONTEND_DIST / PAGE_ROUTES[route], media_type="text/html; charset=utf-8",
                            headers={"Cache-Control": "no-cache"})
    target = (FRONTEND_DIST / path).resolve()
    if FRONTEND_DIST.resolve() not in target.parents or not target.is_file():
        raise ApiError(404, "Not found.")
    if path.startswith(("assets/", "pyodide/")):
        cache = "public, max-age=31536000, immutable"     # file names carry a hash, or the runtime is versioned
    elif target.suffix in (".html", ".js", ".mjs", ".css") or path == "sw.js":
        cache = "no-cache"
    else:
        cache = "public, max-age=3600"
    return FileResponse(target, headers={"Cache-Control": cache})
