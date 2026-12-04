import asyncio

from pamoq.sync_queue import HandOff, SyncQueue


def test_api_hands_syncs_to_workers():
    q = HandOff()
    assert q.enqueue("c1", "t1") is True and q.position("c1") is None and not q.is_running("c1")
    assert q.stats() == {"runner": "worker"} and q.remote
    asyncio.run(q.stop())


def test_in_process_queue_is_not_remote():
    async def run(_):
        return None
    assert not getattr(SyncQueue(run), "remote", False)


def test_abandoned_uploads_are_removed(tmp_path):
    import os
    import time
    from types import SimpleNamespace

    from pamoq import worker
    old, fresh = tmp_path / "t_a" / "old.parquet", tmp_path / "t_a" / "fresh.parquet"
    old.parent.mkdir()
    old.write_bytes(b"x")
    fresh.write_bytes(b"x")
    os.utime(old, (time.time() - 7 * 3600,) * 2)
    svc = SimpleNamespace(settings=SimpleNamespace(uploads_dir=str(tmp_path)))
    assert asyncio.run(worker.purge_uploads(svc)) == 1
    assert not old.exists() and fresh.exists()
