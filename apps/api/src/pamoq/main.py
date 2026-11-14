"""pamoq API entrypoint."""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from pamoq.config import get_settings
from pamoq.db import make_pool, migrate
from pamoq.deps import Services
from pamoq.health import check_all
from pamoq.metabase import BootstrapState, MetabaseClient, bootstrap
from pamoq.routes import auth, datasets, questions
from pamoq.security import Vault

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    svc = Services(
        settings=settings,
        app_db=make_pool(settings.app_database_url),
        warehouse=make_pool(settings.warehouse_database_url),
        metabase=MetabaseClient(settings),
        vault=Vault(settings.master_key.get_secret_value()),
    )
    await svc.app_db.open(wait=True, timeout=30)
    await svc.warehouse.open(wait=True, timeout=30)
    await migrate(svc.app_db)
    app.state.services = svc
    app.state.mb_state = BootstrapState()
    task = asyncio.create_task(bootstrap(svc.metabase, app.state.mb_state))
    yield
    task.cancel()
    await svc.metabase.aclose()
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
app.include_router(questions.router)


@app.get("/health")
async def health() -> dict:
    svc: Services = app.state.services
    return await check_all(svc.settings, svc.metabase, app.state.mb_state)
