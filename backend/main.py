"""FastAPI app. QUANT-12 Trading Desk. Localhost by default. PAPER mode only."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from backend.api.routes import router
from backend.core.config import Settings
from backend.core.orchestrator import Orchestrator
from backend.database.engine import init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("quant12")

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"
LEGACY_INDEX = REPO_ROOT / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    Path(settings.logs_dir).mkdir(parents=True, exist_ok=True)
    init_db(settings.db_path)
    orch = Orchestrator(settings)
    app.state.orchestrator = orch
    # capital initialization attempted on startup; app still serves status if FX blocked
    try:
        await orch.capital.initialize()
    except Exception as e:
        logger.warning("capital init deferred: %s", e)
    # start event bus so events flow even before /api/start
    orch.bus.start()
    yield
    if orch.running:
        await orch.stop()
    else:
        await orch.bus.stop()
        await orch.adapter.close()


app = FastAPI(title="QUANT-12 Trading Desk", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000", "http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"], allow_headers=["*"],
)
app.include_router(router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "app": "QUANT-12 Trading Desk", "mode": "PAPER", "real_orders": False}


# serve built frontend if present; fall back to legacy minimal page
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", response_class=HTMLResponse)
    async def spa(full_path: str):
        if full_path.startswith("api/") or full_path == "ws":
            return HTMLResponse("not found", status_code=404)
        index = FRONTEND_DIST / "index.html"
        if index.exists():
            return FileResponse(index)
        return HTMLResponse("frontend not built", status_code=503)
else:
    @app.get("/", response_class=HTMLResponse)
    async def home():
        if LEGACY_INDEX.exists():
            return LEGACY_INDEX.read_text(encoding="utf-8")
        return HTMLResponse("<h1>QUANT-12 Trading Desk</h1><p>frontend not built</p>")
