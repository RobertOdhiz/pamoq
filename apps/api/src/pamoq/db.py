"""Postgres connection pools and a minimal migration runner."""

import logging
from importlib import resources

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

log = logging.getLogger(__name__)


def make_pool(dsn: str, max_size: int = 10) -> AsyncConnectionPool:
    return AsyncConnectionPool(dsn, min_size=1, max_size=max_size, open=False,
                               kwargs={"row_factory": dict_row, "autocommit": True})


async def migrate(pool: AsyncConnectionPool) -> list[str]:
    """Apply migrations/NNN_*.sql in order, each exactly once."""
    files = sorted(
        (f for f in resources.files("pamoq.migrations").iterdir() if f.name.endswith(".sql")),
        key=lambda f: f.name,
    )
    applied_now = []
    async with pool.connection() as conn:
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        # Serialise concurrent api replicas starting at the same time
        await conn.execute("SELECT pg_advisory_lock(7413)")
        try:
            done = {r["name"] for r in await (await conn.execute(
                "SELECT name FROM schema_migrations")).fetchall()}
            for f in files:
                if f.name in done:
                    continue
                async with conn.transaction():
                    await conn.execute(f.read_text())
                    await conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)",
                                       (f.name,))
                applied_now.append(f.name)
                log.info("applied migration %s", f.name)
        finally:
            await conn.execute("SELECT pg_advisory_unlock(7413)")
    return applied_now
