"""The sync engine, and a process that runs only that.

By default the api runs syncs itself (SYNC_RUNNER=api): simplest, and the smallest footprint on one
server. With several api instances, or to keep long syncs away from web requests, set
SYNC_RUNNER=worker on the api and run `python -m pamoq.worker` (one or more):

- the api no longer schedules or runs syncs; "Sync now" marks the connection queued and due now;
- workers pick up due connections every few seconds, run them with the same self-scaling queue, and
  record a heartbeat that the api's health check shows;
- two workers never run the same connection: sync.claim takes it with one atomic UPDATE.
"""

import asyncio
import contextlib
import json
import logging
import os
import signal
import socket

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from pamoq import sources, sync
from pamoq.config import Settings, get_settings
from pamoq.db import make_pool, migrate
from pamoq.deps import Services
from pamoq.security import Vault
from pamoq.sync_queue import SyncQueue

log = logging.getLogger(__name__)
HEARTBEAT_SECONDS = 15


def services(settings: Settings) -> Services:
    return Services(settings=settings,
                    app_db=make_pool(settings.app_database_url, settings.db_pool_size),
                    warehouse=make_pool(settings.warehouse_database_url, settings.db_pool_size),
                    vault=Vault(settings.master_key.get_secret_value()))


async def start_engine(svc: Services, poll_seconds: float | None = None) -> AsyncIOScheduler:
    """Starts the sync queue and the scheduler (due syncs, expired live-data cache)."""
    s = svc.settings
    svc.queue = SyncQueue(
        lambda cid: sync.run_sync(svc, cid),
        on_timeout=lambda cid: sync.timed_out(svc, cid),
        min_workers=s.sync_workers_min, max_workers=s.sync_workers_max,
        per_worker=s.sync_per_worker, per_tenant=s.sync_per_tenant,
        timeout_s=s.sync_timeout_minutes * 60)
    if s.reset_stuck_on_startup:
        await sync.reset_stuck(svc)
    scheduler = AsyncIOScheduler()
    if poll_seconds:
        scheduler.add_job(sync.run_due_syncs, "interval", args=[svc], seconds=poll_seconds,
                          max_instances=1, coalesce=True)
    else:
        scheduler.add_job(sync.run_due_syncs, "interval", args=[svc], minutes=s.sync_check_minutes,
                          max_instances=1, coalesce=True)
    scheduler.add_job(sources.purge_cache, "interval", args=[svc], minutes=10, max_instances=1, coalesce=True)
    scheduler.add_job(purge_uploads, "interval", args=[svc], hours=1, max_instances=1, coalesce=True)
    scheduler.start()
    return scheduler


UPLOAD_TTL_HOURS = 6


async def purge_uploads(svc: Services) -> int:
    """Previews someone uploaded but never turned into a dataset: their temporary copies go after a
    few hours, so abandoned uploads can't fill the disk."""
    import time
    from pathlib import Path

    def run() -> int:
        cutoff, n = time.time() - UPLOAD_TTL_HOURS * 3600, 0
        for f in Path(svc.settings.uploads_dir).glob("*/*.parquet"):
            try:
                if f.stat().st_mtime < cutoff:
                    f.unlink()
                    n += 1
            except OSError:
                pass
        return n
    n = await asyncio.to_thread(run)
    if n:
        log.info("removed %d abandoned upload(s)", n)
    return n


async def heartbeat(svc: Services, name: str) -> None:
    async with svc.app_db.connection() as conn:
        await conn.execute(
            "INSERT INTO sync_workers (name, seen_at, stats) VALUES (%s, now(), %s) "
            "ON CONFLICT (name) DO UPDATE SET seen_at = now(), stats = EXCLUDED.stats",
            (name, json.dumps(svc.queue.stats())))


async def main() -> None:
    settings = get_settings()
    svc = services(settings)
    await svc.app_db.open(wait=True, timeout=60)
    await svc.warehouse.open(wait=True, timeout=60)
    await migrate(svc.app_db)          # serialised with the api by an advisory lock
    name = f"{socket.gethostname()}:{os.getpid()}"
    scheduler = await start_engine(svc, poll_seconds=settings.worker_poll_seconds)
    scheduler.add_job(heartbeat, "interval", args=[svc, name], seconds=HEARTBEAT_SECONDS)
    await heartbeat(svc, name)
    log.info("sync worker %s started (checks for due syncs every %ss)", name, settings.worker_poll_seconds)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)
    await stop.wait()
    log.info("sync worker %s stopping", name)
    scheduler.shutdown(wait=False)
    await svc.queue.stop()
    async with svc.app_db.connection() as conn:
        await conn.execute("DELETE FROM sync_workers WHERE name = %s", (name,))
    await svc.app_db.close()
    await svc.warehouse.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("apscheduler").setLevel(logging.WARNING)    # it would log every 5-second check
    asyncio.run(main())
