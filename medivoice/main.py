"""MediVoice AI FastAPI application."""
from __future__ import annotations

import logging
import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, rtc
from .api import auth, clinic_admin, clinician, patient, platform_admin, staff
from .auth.accounts import bootstrap_platform_admin
from .config import BASE_DIR, get_settings
from .conversation.graph import ORCHESTRATOR
from .db import SessionLocal, init_db
from .llm import client as llm
from .rag.service import rag_service
from .rag.sources import sync_sources
from .safety.engine import load_rules
from .speech import asr

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("medivoice")
WEB_DIR = BASE_DIR / "web"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with SessionLocal() as db:
        bootstrap_platform_admin(db)
        report = sync_sources(db)
        version = rag_service.rebuild(db)
    log.info("Knowledge sync: %s | index %s", {k: len(v) for k, v in report.items()}, version)
    if asr.available() and os.environ.get("ASR_PRELOAD", "true").lower() == "true":
        threading.Thread(target=asr.warm_up, name="asr-warmup", daemon=True).start()
    log.info("Orchestrator=%s ASR=%s LLM=%s Ruleset=%s", ORCHESTRATOR, asr.available(), llm.model_version(),
             load_rules()["version"])
    yield
    await rtc.manager.close_all()


app = FastAPI(title="MediVoice AI", version=__version__, lifespan=lifespan,
              description="AI healthcare voice intake assistant. Not a clinician or emergency service.",
              # No OpenTelemetry request-log export: keeps request details out of external log pipelines by default.
              telemetry={"logs": False})


CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Permissions-Policy"] = "microphone=(self), camera=(), geolocation=()"
    response.headers["Content-Security-Policy"] = CSP
    if get_settings().is_production:
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    return response


for r in (auth, patient, clinician, clinic_admin, platform_admin, staff):
    app.include_router(r.router)


@app.get("/health")
def health():
    return {"status": "ok", "version": __version__, "orchestrator": ORCHESTRATOR, "asr_available": asr.available(),
            "asr_ready": asr.ready(), "live_voice_available": rtc.available(), "live_streams": len(rtc.manager.peers),
            "llm": llm.model_version(), "ruleset": load_rules()["version"], "rag_index": rag_service.index_version}


app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")

PAGES = {"/": "index.html", "/about": "about.html", "/features": "features.html", "/login": "login.html",
         "/register": "register.html", "/app": "app.html"}


def _page(filename: str):
    def handler():
        return FileResponse(WEB_DIR / filename, media_type="text/html")
    return handler


for _path, _file in PAGES.items():
    app.add_api_route(_path, _page(_file), methods=["GET"], include_in_schema=False)


@app.get("/clinician", include_in_schema=False)
def legacy_clinician():
    return RedirectResponse("/app", status_code=308)
