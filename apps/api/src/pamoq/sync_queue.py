"""A self-scaling queue for connector syncs.

- Workers scale with the backlog: one worker per `per_worker` queued syncs, between `min_workers`
  and `max_workers`; extra workers exit after being idle for a while.
- "Sync now" clicks (priority 0) go ahead of scheduled syncs (priority 1).
- A connection is never queued twice.
- Fairness: at most `per_tenant` syncs run at once for any one workspace, so a workspace with many
  connections can't starve everyone else. Its extra syncs wait while other workspaces' run.
- Every sync has a time limit, so one slow source can't hold a worker forever.
"""

import asyncio
import itertools
import logging
import math
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

NOW, SCHEDULED = 0, 1


class HandOff:
    """The api's stand-in for the queue when separate workers run syncs (SYNC_RUNNER=worker):
    enqueueing only marks the connection due (see sync.enqueue); a worker picks it up."""

    remote = True

    def enqueue(self, connection_id: str, tenant_id: str, priority: int = SCHEDULED) -> bool:
        return True

    def position(self, connection_id: str) -> int | None:
        return None

    def is_running(self, connection_id: str) -> bool:
        return False                      # callers also check the connection's status

    def stats(self) -> dict:
        return {"runner": "worker"}

    async def stop(self) -> None:
        return None


@dataclass(order=True)
class Job:
    priority: int
    seq: int
    connection_id: str = field(compare=False)
    tenant_id: str = field(compare=False)


class SyncQueue:
    def __init__(self, run: Callable[[str], Awaitable[None]], *, min_workers: int = 1,
                 max_workers: int = 6, per_worker: int = 3, per_tenant: int = 2,
                 timeout_s: float = 900, idle_s: float = 30,
                 on_timeout: Callable[[str], Awaitable[None]] | None = None):
        self._run, self._on_timeout = run, on_timeout
        self.min_workers, self.max_workers = min_workers, max_workers
        self.per_worker, self.per_tenant = per_worker, per_tenant
        self.timeout_s, self.idle_s = timeout_s, idle_s
        self._q: asyncio.PriorityQueue[Job] = asyncio.PriorityQueue()
        self._seq = itertools.count()
        self._queued: dict[str, Job] = {}
        self._running: dict[str, str] = {}          # connection_id -> tenant_id
        self._tenant_running: Counter[str] = Counter()
        self._workers: set[asyncio.Task] = set()
        self.peak_workers = 0
        self.completed = 0

    # --- public API ---------------------------------------------------------------------------

    def enqueue(self, connection_id: str, tenant_id: str, priority: int = SCHEDULED) -> bool:
        """Returns False if it's already queued or running."""
        cid = str(connection_id)
        if cid in self._running:
            return False
        if cid in self._queued:
            if priority < self._queued[cid].priority:  # a click upgrades a scheduled sync
                # Never mutate an entry inside the heap; the old one is skipped as superseded
                self._queued.pop(cid)
            else:
                return False
        job = Job(priority, next(self._seq), cid, str(tenant_id))
        self._queued[cid] = job
        self._q.put_nowait(job)
        self._scale()
        return True

    def position(self, connection_id: str) -> int | None:
        """1-based place in line, or None if not waiting."""
        job = self._queued.get(str(connection_id))
        if not job:
            return None
        ahead = [j for j in self._queued.values() if (j.priority, j.seq) < (job.priority, job.seq)]
        return len(ahead) + 1

    def is_running(self, connection_id: str) -> bool:
        return str(connection_id) in self._running

    def stats(self) -> dict:
        return {"queued": len(self._queued), "running": len(self._running),
                "workers": len(self._workers), "peak_workers": self.peak_workers,
                "completed": self.completed}

    async def drain(self) -> None:
        """Wait until nothing is queued or running (for tests and shutdown)."""
        while self._queued or self._running:
            await asyncio.sleep(0.01)

    async def stop(self) -> None:
        for w in list(self._workers):
            w.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)

    # --- internals ------------------------------------------------------------------------------

    def _desired_workers(self) -> int:
        want = math.ceil(len(self._queued) / self.per_worker) + len(self._running)
        return max(self.min_workers, min(self.max_workers, want))

    def _scale(self) -> None:
        self._workers = {w for w in self._workers if not w.done()}
        while len(self._workers) < self._desired_workers():
            task = asyncio.create_task(self._worker())
            self._workers.add(task)
        self.peak_workers = max(self.peak_workers, len(self._workers))

    async def _next_job(self) -> Job:
        """Next job whose workspace is under its concurrency limit; others wait their turn."""
        skipped: list[Job] = []
        try:
            while True:
                job = await asyncio.wait_for(self._q.get(), timeout=self.idle_s)
                if self._queued.get(job.connection_id) is not job:
                    continue  # superseded entry
                if self._tenant_running[job.tenant_id] >= self.per_tenant:
                    skipped.append(job)
                    if self._q.empty():
                        await asyncio.sleep(0.05)
                        for s in skipped:
                            self._q.put_nowait(s)
                        skipped.clear()
                    continue
                return job
        finally:
            for s in skipped:
                self._q.put_nowait(s)

    async def _worker(self) -> None:
        while True:
            try:
                job = await self._next_job()
            except TimeoutError:
                if len(self._workers) > self.min_workers:
                    self._workers.discard(asyncio.current_task())
                    return  # idle: scale down
                continue
            self._queued.pop(job.connection_id, None)
            self._running[job.connection_id] = job.tenant_id
            self._tenant_running[job.tenant_id] += 1
            try:
                await asyncio.wait_for(self._run(job.connection_id), timeout=self.timeout_s)
            except TimeoutError:
                log.warning("sync %s exceeded %ss", job.connection_id, self.timeout_s)
                if self._on_timeout:
                    await self._on_timeout(job.connection_id)
            except Exception:
                log.exception("sync %s crashed", job.connection_id)
            finally:
                self._running.pop(job.connection_id, None)
                self._tenant_running[job.tenant_id] -= 1
                self.completed += 1
                self._scale()
