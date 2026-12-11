"""FastAPI application factory. Run:  uvicorn app.main:app --reload"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .auth import CSRF_HEADER, CSRF_VALUE, LoginThrottle, user_from_request
from .config import STATIC_DIR, Settings, load_settings
from .db import init_db
from .routes import assignments, auth, certifications, equipment, export, meta, technicians, users

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


class NoCacheStatic(StaticFiles):
    """Static files are revalidated on every load so edited JS/CSS shows up immediately."""

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    init_db(settings)
    app = FastAPI(title="ANDE Personnel Scheduler", version=__version__,
                  docs_url="/api/docs" if settings.is_dev else None, redoc_url=None, openapi_url="/api/openapi.json" if settings.is_dev else None)
    app.state.settings = settings
    app.state.login_throttle = LoginThrottle()

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        # CSRF defence: state-changing API calls must carry a custom header (browsers
        # can't add it cross-site without CORS, which this app never enables).
        if request.method in UNSAFE and request.url.path.startswith("/api/"):
            if request.headers.get(CSRF_HEADER, "").lower() != CSRF_VALUE:
                return JSONResponse({"detail": "Missing X-Requested-With header."}, status_code=403)
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if request.url.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    for r in (auth, meta, technicians, assignments, certifications, equipment, export, users):
        app.include_router(r.router)

    @app.get("/api/health", include_in_schema=False)
    def health():
        return {"status": "ok", "version": __version__}

    @app.get("/", include_in_schema=False)
    def index(request: Request):
        if not user_from_request(request):
            return RedirectResponse("/login", status_code=302)
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/login", include_in_schema=False)
    def login_page(request: Request):
        if user_from_request(request):
            return RedirectResponse("/", status_code=302)
        return FileResponse(STATIC_DIR / "login.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", NoCacheStatic(directory=STATIC_DIR), name="static")
    return app


app = create_app()
