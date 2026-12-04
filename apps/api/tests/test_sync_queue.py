import asyncio

from pamoq.sync_queue import NOW, SCHEDULED, SyncQueue


def run(coro):
    return asyncio.run(coro)


def test_workers_scale_with_backlog_and_back_down():
    async def main():
        active, peak = 0, 0

        async def job(cid):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.05)
            active -= 1

        q = SyncQueue(job, min_workers=1, max_workers=5, per_worker=2, per_tenant=10, idle_s=0.1)
        assert q.stats()["workers"] == 0
        for i in range(20):                      # 20 syncs across 20 workspaces
            q.enqueue(f"c{i}", f"t{i}")
        await q.drain()
        assert q.completed == 20
        assert q.peak_workers == 5 and peak == 5  # scaled up to the cap
        await asyncio.sleep(0.3)
        assert q.stats()["workers"] == 1          # idle workers exited, minimum kept
        await q.stop()

        q2 = SyncQueue(job, min_workers=1, max_workers=5, per_worker=2, idle_s=0.1)
        q2.enqueue("only", "t")                   # light load stays on one worker
        await q2.drain()
        assert q2.peak_workers == 1
        await q2.stop()
    run(main())


def test_one_workspace_cannot_hog_the_queue():
    async def main():
        running: dict[str, int] = {}
        worst: dict[str, int] = {}
        order = []

        async def job(cid):
            t = cid.split("-")[0]
            running[t] = running.get(t, 0) + 1
            worst[t] = max(worst.get(t, 0), running[t])
            order.append(cid)
            await asyncio.sleep(0.03)
            running[t] -= 1

        q = SyncQueue(job, max_workers=6, per_worker=1, per_tenant=2, idle_s=0.1)
        for i in range(10):
            q.enqueue(f"big-{i}", "big")          # one workspace with 10 connections
        q.enqueue("small-0", "small")             # another workspace queued after them
        await q.drain()
        assert worst["big"] <= 2                  # never more than 2 at once for one workspace
        assert order.index("small-0") <= 3        # small workspace didn't wait behind all 10
        await q.stop()
    run(main())


def test_dedupe_priority_and_positions():
    async def main():
        gate = asyncio.Event()
        order = []

        async def job(cid):
            order.append(cid)
            await gate.wait()

        q = SyncQueue(job, max_workers=1, per_worker=100, idle_s=1)
        q.enqueue("a", "t1")
        await asyncio.sleep(0.01)                 # "a" starts running and blocks the only worker
        assert q.is_running("a") and not q.enqueue("a", "t1")
        q.enqueue("b", "t2", SCHEDULED)
        q.enqueue("c", "t3", SCHEDULED)
        assert not q.enqueue("b", "t2", SCHEDULED)  # already queued
        q.enqueue("d", "t4", NOW)                 # a click jumps the scheduled ones
        assert q.position("d") == 1 and q.position("b") == 2 and q.position("c") == 3
        q.enqueue("c", "t3", NOW)                 # clicking a queued one upgrades it
        assert q.position("c") == 2
        gate.set()
        await q.drain()
        assert order == ["a", "d", "c", "b"]
        await q.stop()
    run(main())


def test_slow_sync_times_out_and_frees_the_worker():
    async def main():
        timed_out = []

        async def job(cid):
            await asyncio.sleep(10 if cid == "slow" else 0.01)

        async def on_timeout(cid):
            timed_out.append(cid)

        q = SyncQueue(job, max_workers=1, timeout_s=0.1, idle_s=1, on_timeout=on_timeout)
        q.enqueue("slow", "t1")
        q.enqueue("fast", "t2")
        await asyncio.wait_for(q.drain(), timeout=2)
        assert timed_out == ["slow"] and q.completed == 2
        await q.stop()
    run(main())
