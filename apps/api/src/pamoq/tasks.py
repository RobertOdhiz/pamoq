"""Work that outlives the request that started it (building a dataset after an upload, rebuilding a
dashboard). Not FastAPI's BackgroundTasks: those run inside the request's connection, so the next
request on that keep-alive connection (the web proxy reuses them) waits until the work is done."""

import asyncio
import logging
from collections.abc import Coroutine

log = logging.getLogger(__name__)
_running: set[asyncio.Task] = set()         # keeps the tasks alive until they finish


def spawn(coro: Coroutine, name: str) -> asyncio.Task:
    task = asyncio.create_task(coro, name=name)
    _running.add(task)

    def done(t: asyncio.Task) -> None:
        _running.discard(t)
        if not t.cancelled() and t.exception():
            log.error("background task %s failed", name, exc_info=t.exception())
    task.add_done_callback(done)
    return task


_limits: dict[str, asyncio.Semaphore] = {}


def limit(kind: str, n: int) -> asyncio.Semaphore:
    """At most n of this kind of work at once (reading big files is the memory peak on small servers)."""
    if kind not in _limits:
        _limits[kind] = asyncio.Semaphore(max(1, n))
    return _limits[kind]
