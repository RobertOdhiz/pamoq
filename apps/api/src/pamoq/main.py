"""pamoq API entrypoint."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from pamoq import model_providers, worker
from pamoq.config import get_settings
from pamoq.db import migrate
from pamoq.deps import Services
from pamoq.diagnostics import DiagnosticsMiddleware, maintain
from pamoq.guard import SecurityMiddleware
from pamoq.health import check_all
from pamoq.routes import (
    account,
    auth,
    combined,
    connections,
    datasets,
    diagnostics,
    google,
    models,
    questions,
    team,
    workspace,
)
from pamoq.routes import sql as sql_routes
from pamoq.sync_queue import HandOff

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("apscheduler").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    svc = worker.services(settings)
    await svc.app_db.open(wait=True, timeout=30)
    await svc.warehouse.open(wait=True, timeout=30)
    await migrate(svc.app_db)
    app.state.services = svc
    if settings.resume_interrupted_on_startup:
        await datasets.resume_interrupted(svc)
    # Syncs run here by default; with SYNC_RUNNER=worker, separate processes run them (worker.py)
    scheduler = None
    if settings.sync_runner == "api":
        scheduler = await worker.start_engine(svc)
    else:
        svc.queue = HandOff()
    cleanup = asyncio.create_task(maintain(svc), name="diagnostics retention")
    try:
        yield
    finally:
        cleanup.cancel()
        with suppress(asyncio.CancelledError):
            await cleanup
    if scheduler:
        scheduler.shutdown(wait=False)
        await svc.queue.drain()
    await svc.queue.stop()
    await svc.app_db.close()
    await svc.warehouse.close()


app = FastAPI(title="pamoq API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().web_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(datasets.router)
app.include_router(diagnostics.router)
app.include_router(questions.router)
app.include_router(connections.router)
app.include_router(workspace.router)
app.include_router(team.router)
app.include_router(models.router)
app.include_router(google.router)
app.include_router(account.router)
app.include_router(combined.router)
app.include_router(sql_routes.router)
app.add_middleware(DiagnosticsMiddleware)
app.add_middleware(SecurityMiddleware, allowed_origins=get_settings().web_origins)


@app.exception_handler(model_providers.AnalysisUnavailable)
async def analysis_unavailable(_request: Request, exc: model_providers.AnalysisUnavailable):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.get("/health")
async def health() -> dict:
    svc: Services = app.state.services
    out = await check_all(svc.settings)
    if svc.settings.sync_runner == "worker":
        # Syncs run in separate workers: healthy while at least one has reported in recently
        async with svc.app_db.connection() as conn:
            rows = await (await conn.execute(
                "SELECT name, stats FROM sync_workers WHERE seen_at > now() - interval '1 minute'")).fetchall()
        out["services"]["sync_worker"] = {
            "ok": bool(rows), "state": "ok" if rows else "down",
            "detail": f"{len(rows)} worker{'s' if len(rows) != 1 else ''} running" if rows else
                      "No sync worker is running: start `python -m pamoq.worker`"}
        if not rows:
            out["status"] = "degraded"
    return {**out, "sync_queue": svc.queue.stats()}
