"""
SERS — Smart Emergency Response System · FastAPI entry point.

Architecture : 3-Tier Layered (Client–Server), Modular Monolith, RESTful API
  Presentation: HTML/CSS/JS Frontend (5 pages)
  Application : FastAPI (sync endpoints in threadpool) + ML service
  Data        : SQLite (dev) / PostgreSQL (prod) + STATS19 historical store
"""
import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE_DIR     = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))
FRONTEND_DIR = BASE_DIR.parent / "Frontend"


# ── Lifespan (startup / shutdown) ─────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Load ML pipeline (download once if not cached)
    from services.ml_service import load_pipeline
    load_pipeline()

    # 2. Init DB schema + seed hospitals & users
    from database import init_db
    init_db()
    logger.info("[SERS] Database ready.")

    # 3. Pre-warm STATS19 dashboard baseline cache for instant Traffic Intel load
    from routers.dashboard_router import _load_stats19_baseline
    _load_stats19_baseline(None, None)
    logger.info("[SERS] STATS19 baseline warmed.")

    yield
    logger.info("[SERS] Shutting down.")


# ── App ────────────────────────────────────────────────────────────────────────
app = FastAPI(
    title       = "SERS — Smart Emergency Response System",
    version     = "1.0.0",
    description = (
        "AI-powered road accident severity prediction (ML Pipeline, STATS19 trained) "
        "and automated emergency routing for the UK. "
        "Visit /docs for the interactive Swagger UI."
    ),
    lifespan    = lifespan,
)

# ── CORS ───────────────────────────────────────────────────────────────────────
# Do NOT combine allow_origins=["*"] with allow_credentials=True — browsers reject it.
# Read origins from env var; default covers common local dev ports.
_raw = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:8000,http://127.0.0.1:8000,"
    "http://localhost:3000,http://localhost:5500,http://127.0.0.1:5500,"
    "http://localhost:5501,http://127.0.0.1:5501,"
    "http://localhost:4200,http://localhost:8080",
)
_origins = [o.strip() for o in _raw.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# ── Static frontend ────────────────────────────────────────────────────────────
if FRONTEND_DIR.exists():
    app.mount("/app", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")

# ── Dash STATS19 Analytics (/analytics/) ──────────────────────────────────────
from a2wsgi import WSGIMiddleware
from dashboard import create_dash_app

_dash_app = create_dash_app(requests_pathname_prefix="/analytics/")
app.mount("/analytics", WSGIMiddleware(_dash_app.server), name="analytics")

# ── Routers ────────────────────────────────────────────────────────────────────
from routers.auth_router      import router as auth_router
from routers.incidents_router import router as incidents_router
from routers.alerts_router    import router as alerts_router
from routers.dashboard_router import router as dashboard_router

app.include_router(auth_router)
app.include_router(incidents_router)
app.include_router(alerts_router)
app.include_router(dashboard_router)


# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/api/v1/health", tags=["System"], summary="System health check")
def health():
    from services.ml_service import get_pipeline
    from database import SessionLocal, Incident
    from routers.dashboard_router import _load_stats19_baseline
    base = _load_stats19_baseline(None, None)
    db = SessionLocal()
    try:
        live_n = db.query(Incident).count()
    finally:
        db.close()
    return {
        "status":           "ok",
        "model_loaded":     get_pipeline() is not None,
        "total_collisions": base["total_collisions"] + live_n,
    }


# ── Root & Favicon ─────────────────────────────────────────────────────────────
@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    icon_path = FRONTEND_DIR / "assets" / "favicon.svg"
    if icon_path.exists():
        return FileResponse(icon_path, media_type="image/svg+xml")
    return RedirectResponse(url="/app/assets/favicon.svg")


@app.get("/", include_in_schema=False)
def root():
    if FRONTEND_DIR.exists():
        return RedirectResponse(url="/app")
    return {"message": "SERS API running. Visit /docs"}
