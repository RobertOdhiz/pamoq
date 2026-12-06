"""Runs connector syncs (on demand and on a schedule) and turns synced tables into datasets."""

import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import requests
from psycopg import sql
from psycopg.types.json import Jsonb

from pamoq import autodash, connectors, dbconnect, replica, schedule, sources, tenants
from pamoq.deps import Services, load_tenant
from pamoq.diagnostics import record
from pamoq.ingest import Column, safe_identifier
from pamoq.routes.datasets import _update, fail_dataset, publish_dataset
from pamoq.routes.google import resolve_secrets
from pamoq.sync_queue import NOW, SCHEDULED

log = logging.getLogger(__name__)

PG_TYPES = {
    "smallint": "integer", "integer": "integer", "bigint": "integer",
    "real": "decimal", "double precision": "decimal", "numeric": "decimal",
    "boolean": "boolean", "date": "date",
    "timestamp without time zone": "timestamp", "timestamp with time zone": "timestamp",
    "text": "text", "character varying": "text",
}


async def table_columns(svc: Services, schema: str, table: str) -> list[Column]:
    """Columns users and the AI should see: no dlt bookkeeping, no raw JSON blobs."""
    async with svc.warehouse.connection() as conn:
        cur = await conn.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
            (schema, table))
        rows = await cur.fetchall()
    return [Column(name=r["column_name"], label=r["column_name"].replace("__", " ").replace("_", " "),
                   type=PG_TYPES[r["data_type"]])
            for r in rows
            if not r["column_name"].startswith(("_dlt", "_pamoq")) and r["data_type"] in PG_TYPES]


async def register_table(svc: Services, tenant: dict, connection: dict,
                         synced: connectors.SyncedTable) -> None:
    if synced.unchanged:      # same content as last time: its dataset and dashboard are already current
        async with svc.app_db.connection() as conn:
            ds = await (await conn.execute("SELECT status FROM datasets WHERE tenant_id = %s AND table_name = %s",
                                           (tenant["id"], synced.table))).fetchone()
        if ds and ds["status"] != "error":
            return
    columns = await table_columns(svc, tenant["slug"], synced.table)
    async with svc.warehouse.connection() as wh:
        profiles = await autodash.profile_sql(wh, tenant["slug"], synced.table, columns)
    rows = profiles[0].rows if profiles else 0
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM datasets WHERE tenant_id = %s AND table_name = %s",
            (tenant["id"], synced.table))
        ds = await cur.fetchone()
        if ds:
            await conn.execute(
                "UPDATE datasets SET row_count = %s, columns = %s, cleaning = %s, updated_at = now() "
                "WHERE id = %s",
                (rows, Jsonb([c.dict() for c in columns]), Jsonb(synced.cleaning), ds["id"]))
            if ds["status"] == "ready":
                return  # dashboards are SQL over the live table, so they're already current
        else:
            cur = await conn.execute(
                "INSERT INTO datasets (id, tenant_id, connection_id, name, table_name, source, "
                "status, detail, row_count, columns, cleaning) VALUES (%s,%s,%s,%s,%s,'connector',"
                "'analysing','Analysing your columns',%s,%s,%s) RETURNING *",
                (uuid.uuid4(), tenant["id"], connection["id"], synced.name, synced.table, rows,
                 Jsonb([c.dict() for c in columns]), Jsonb(synced.cleaning)))
            ds = await cur.fetchone()
    if rows == 0:
        await _update(svc, ds["id"], status="ready", detail="No rows yet. We'll check again on the next sync.")
        return
    # The data is in; the AI reads the columns and builds the dashboard in the background, so a sheet
    # with many tabs (or an API with many routes) finishes syncing in time and each dataset appears
    # as soon as its own dashboard is ready.
    task = asyncio.create_task(_publish(svc, tenant, ds, profiles, synced.table))
    _background.add(task)
    task.add_done_callback(_background.discard)


_background: set[asyncio.Task] = set()   # keeps fire-and-forget tasks alive
_publishing = asyncio.Semaphore(2)       # at most two dashboards at a time, so the AI isn't swamped


async def _publish(svc: Services, tenant: dict, ds: dict, profiles, table: str) -> None:
    async with _publishing:
        try:
            await publish_dataset(svc, tenant, ds, profiles)
        except Exception as e:
            log.exception("publishing %s failed", table)
            await fail_dataset(svc, tenant["id"], ds["id"],
                               f"Couldn't build the dashboard ({e.__class__.__name__}).", build=True)


async def register_live(svc: Services, tenant: dict, connection: dict, secrets: dict) -> str:
    """A live database: no rows are copied. Each chosen table becomes a dataset that reads from the
    database; on every scheduled check pamoq refreshes the structure and row counts, rebuilds a
    dashboard whose columns changed, and drops datasets for tables that are gone."""
    connector = connectors.get("database")
    tables = connector.chosen(connection["config"], await connector.tables(connection["config"], secrets))
    spec = dbconnect.spec_of(connection["config"])
    async with svc.app_db.connection() as conn:
        existing = {d["table_name"]: d for d in await (await conn.execute(
            "SELECT * FROM datasets WHERE connection_id = %s", (connection["id"],))).fetchall()}
    keep, publish, taken = set(), [], set()
    for t in tables:
        handle = f"{connection['table_prefix']}_{safe_identifier(t.name, taken, fallback='table')}"[:60]
        keep.add(handle)
        remote = {"table": t.name, "schema": spec.schema_name}
        ds = existing.get(handle)
        async with svc.app_db.connection() as conn:
            if ds:
                changed = [(c["name"], c["type"]) for c in ds["columns"]] != [(c["name"], c["type"]) for c in t.columns]
                await conn.execute(
                    "UPDATE datasets SET row_count = %s, columns = %s, remote = %s, updated_at = now() WHERE id = %s",
                    (t.rows if t.rows >= 0 else None, Jsonb(t.columns) if changed else Jsonb(ds["columns"]), Jsonb(remote), ds["id"]))
                if changed or ds["status"] == "error":
                    publish.append(await (await conn.execute("SELECT * FROM datasets WHERE id = %s", (ds["id"],))).fetchone())
                continue
            ds = await (await conn.execute(
                "INSERT INTO datasets (id, tenant_id, connection_id, name, table_name, source, status, detail, "
                "row_count, columns, remote) VALUES (%s,%s,%s,%s,%s,'live','analysing','Analysing your columns',"
                "%s,%s,%s) RETURNING *",
                (uuid.uuid4(), tenant["id"], connection["id"], f"{connection['name']} · {t.name}", handle,
                 t.rows if t.rows >= 0 else None, Jsonb(t.columns), Jsonb(remote)))).fetchone()
            publish.append(ds)
    gone = [d["id"] for h, d in existing.items() if h not in keep]
    if gone:
        async with svc.app_db.connection() as conn:
            await conn.execute("DELETE FROM datasets WHERE id = ANY(%s)", (gone,))
    for ds in publish:
        task = asyncio.create_task(_publish_live(svc, tenant, ds))
        _background.add(task)
        task.add_done_callback(_background.discard)
    n = len(tables)
    return f"Reading {n} table{'s' if n != 1 else ''} live; nothing is copied."


async def _publish_live(svc: Services, tenant: dict, ds: dict) -> None:
    async with _publishing:
        try:
            source = await sources.for_datasets(svc, tenant, [ds])
            cols = [Column(c["name"], c["label"], c["type"]) for c in ds["columns"]]
            profiles = await source.profile_sql(ds["table_name"], cols)
            rows = profiles[0].rows if profiles else 0
            await _update(svc, ds["id"], row_count=rows)
            if rows == 0:
                await _update(svc, ds["id"], status="ready", detail="No rows yet. We'll check again on the next sync.")
                return
            await publish_dataset(svc, tenant, ds, profiles)
        except Exception as e:
            log.exception("publishing live %s failed", ds["table_name"])
            await fail_dataset(svc, tenant["id"], ds["id"],
                               f"Couldn't build the dashboard ({e.__class__.__name__}).", build=True)


async def sync_replica(svc: Services, tenant: dict, connection: dict, secrets: dict) -> str:
    """A replica: copies the chosen tables into the workspace once, then keeps them in sync the
    lightest way each table allows (see replica.py). Progress is saved table by table, so an
    interrupted sync picks up where it stopped."""
    connector = connectors.get("database")
    config = connection["config"]
    spec = dbconnect.spec_of(config)
    try:
        infos = connector.chosen(config, await connector.tables(config, secrets))
        src = replica.source_for(connector.engine(config, secrets))
        async with svc.app_db.connection() as conn:
            saved = await replica.load_tables(conn, connection["id"])
            used = await replica.workspace_bytes(conn, tenant["id"], connection["id"])
        limits = replica.Limits(svc.settings.replica_max_rows, svc.settings.replica_max_mb * 2**20, used)
        slot = replica.slot_name(connection["id"])

        logged: set[str] = set()
        fresh_slot = streams = False
        if spec.engine == "postgres" and spec.change_log:
            problems, logged = await src.change_log_problems(spec.publication)
            if problems:
                raise connectors.ConnectorError(
                    "The change log can't be used yet: " + "; ".join(problems) + ". Fix that, or switch the change "
                    "log off to keep the replica in sync by changed rows instead.")
            fresh_slot = await src.ensure_slot(slot)
        if spec.engine == "mongodb" and infos:
            streams = await src.streams_supported(infos[0].name)

        taken = {r["target"] for r in saved.values()}
        tables: list[replica.Table] = []
        for info in infos:
            prior = saved.get(info.name)
            t = replica.Table(
                source=info.name,
                target=prior["target"] if prior else
                f"{connection['table_prefix']}_{safe_identifier(info.name, taken, fallback='table')}"[:60],
                columns=[], keys=list(prior["keys"]) if prior else [],
                method=prior["method"] if prior else "", cursor=prior["cursor_column"] if prior else None,
                state=dict(prior["state"]) if prior else {}, row_count=prior["row_count"] if prior else None,
                bytes=prior["bytes"] if prior else None, copied_at=prior["copied_at"] if prior else None,
                keys_checked_at=prior["keys_checked_at"] if prior else None,
                stored_columns=list(prior["columns"]) if prior else [])
            t.columns = replica.target_columns(spec.engine, info, t.stored_columns)
            await replica.plan(src, info, t, change_log=spec.change_log, logged=logged, streams=streams)
            if prior is None or (fresh_slot and t.method == "change_log"):
                t.resync = True
            tables.append(t)
    except dbconnect.DbError as e:
        raise connectors.ConnectorError(str(e)) from None

    scratch = f"{connection['table_prefix']}_pamoq_new_"
    async with replica.Warehouse(svc.settings.warehouse_database_url, tenant["slug"],
                                 tenants.loader_role(tenant["slug"]), scratch) as wh:
        await wh.drop_scratch(scratch)
        run = replica.Run(src, wh, limits, slot, spec.publication, scratch)
        chosen = {t.source for t in tables}
        for source, r in saved.items():          # tables no longer chosen: remove their copy
            if source not in chosen:
                await wh.drop(r["target"])
                async with svc.app_db.connection() as conn:
                    await conn.execute("DELETE FROM datasets WHERE tenant_id = %s AND table_name = %s",
                                       (tenant["id"], r["target"]))
                    await conn.execute("DELETE FROM replica_tables WHERE connection_id = %s AND source = %s",
                                       (connection["id"], source))

        async def save(t: replica.Table) -> None:
            t.row_count, t.bytes = await wh.size(t.target)
            run.limits.used_elsewhere = used + sum(x.bytes or 0 for x in tables if x is not t)
            async with svc.app_db.connection() as conn:
                await replica.save_table(conn, connection["id"], t)

        try:
            for t in tables:
                now = datetime.now(UTC)
                run.limits.used_elsewhere = used + sum(x.bytes or 0 for x in tables if x is not t)
                if t.method == "change_log" and spec.engine == "postgres" and not t.resync:
                    continue                      # applied together from the change log below
                try:
                    if t.resync or (t.method == "full" and (not t.copied_at or now - t.copied_at >= replica.FULL_EVERY)):
                        await run.copy(t)
                    elif t.method == "changes":
                        await run.changed_rows(t)
                        if not t.keys_checked_at or now - t.keys_checked_at >= replica.KEY_CHECK_EVERY:
                            await run.remove_deleted(t)
                    elif t.method == "change_log":
                        await run.mongo_stream(t)
                except replica.Resync as e:
                    log.info("replica %s.%s copied again: %s", connection["id"], t.source, e)
                    await run.copy(t)
                await save(t)

            logged_tables = [t for t in tables if t.method == "change_log" and spec.engine == "postgres"]
            if logged_tables:
                try:
                    await run.pg_log(logged_tables)
                except replica.Resync as e:
                    log.warning("replica %s change log restarted: %s", connection["id"], e)
                    await src.ensure_slot(slot)     # replaces the invalidated slot
                    for t in logged_tables:
                        t.resync = True
                for t in logged_tables:
                    if t.resync:
                        await run.copy(t)
                    await save(t)
        except replica.ReplicaError as e:
            raise connectors.ConnectorError(str(e)) from None
        except dbconnect.DbError as e:
            raise connectors.ConnectorError(str(e)) from None

    for t in tables:
        await register_replica(svc, tenant, connection, t)
    return replica.summary_text(tables)


async def register_replica(svc: Services, tenant: dict, connection: dict, t: "replica.Table") -> None:
    """The dataset over a replicated table: created (with its dashboard) the first time, then only
    its row count changes, unless the columns did, in which case the dashboard is rebuilt."""
    async with svc.app_db.connection() as conn:
        ds = await (await conn.execute("SELECT * FROM datasets WHERE tenant_id = %s AND table_name = %s",
                                       (tenant["id"], t.target))).fetchone()
    if not ds:
        await register_table(svc, tenant, connection,
                             connectors.SyncedTable(t.target, f"{connection['name']} · {t.source}"))
        return
    columns = await table_columns(svc, tenant["slug"], t.target)
    same = [(c["name"], c["type"]) for c in ds["columns"]] == [(c.name, c.type) for c in columns]
    async with svc.app_db.connection() as conn:
        await conn.execute("UPDATE datasets SET row_count = %s, columns = %s, source = 'connector', remote = NULL, "
                           "updated_at = now() WHERE id = %s",
                           (t.row_count, Jsonb([c.dict() for c in columns]), ds["id"]))
        if same and ds["status"] != "error":
            return
        ds = await (await conn.execute("SELECT * FROM datasets WHERE id = %s", (ds["id"],))).fetchone()
    if not t.row_count:
        await _update(svc, ds["id"], status="ready", detail="No rows yet. We'll check again on the next sync.")
        return
    async with svc.warehouse.connection() as wh:
        profiles = await autodash.profile_sql(wh, tenant["slug"], t.target, columns)
    task = asyncio.create_task(_publish(svc, tenant, ds, profiles, t.target))
    _background.add(task)
    task.add_done_callback(_background.discard)


async def claim(svc: Services, connection_id) -> dict | None:
    """Marks a connection as syncing unless another sync already holds it."""
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "UPDATE connections SET status = 'syncing', detail = 'Syncing…' "
            "WHERE id = %s AND status <> 'syncing' RETURNING *", (connection_id,))
        return await cur.fetchone()


def next_sync(connection: dict, tz: str, last_sync: datetime | None) -> datetime | None:
    return schedule.next_run(schedule.parse(connection["schedule"]), tz, datetime.now(UTC),
                             last_sync=last_sync)


RETRY_SOON = timedelta(minutes=10)
TRANSIENT_ATTEMPTS = 3


def is_transient(exc: BaseException) -> bool:
    """Network blips worth retrying: dropped connections, timeouts, truncated downloads."""
    seen = exc
    while seen is not None:
        if isinstance(seen, (requests.ConnectionError, requests.Timeout,
                             requests.exceptions.ChunkedEncodingError, httpx.TransportError,
                             TimeoutError, ConnectionError)):
            return True
        seen = seen.__cause__ or seen.__context__
    return False


async def finish(svc: Services, connection: dict, status: str, detail: str,
                 retry_soon: bool = False, *, event: str | None = None) -> None:
    """Records the result and when the next sync is due (soon after a network failure)."""
    now = datetime.now(UTC)
    tenant = await load_tenant(svc, connection["tenant_id"])
    nxt = next_sync(connection, tenant["timezone"], now)
    if retry_soon:
        nxt = min(nxt, now + RETRY_SOON) if nxt else now + RETRY_SOON
    reference = uuid.uuid4()
    if status == "error":
        detail = f"{detail} Reference: {reference}"
    async with svc.app_db.connection() as conn:
        await conn.execute(
            "UPDATE connections SET status = %s, detail = %s, last_sync_at = %s, next_sync_at = %s "
            "WHERE id = %s", (status, detail, now, nxt, connection["id"]))
    await record(svc, connection["tenant_id"], "connection", "error" if status == "error" else "info",
                 event or ("sync_failed" if status == "error" else "sync_succeeded"),
                 resource_id=connection["id"], reference=reference)


async def run_sync(svc: Services, connection_id) -> None:
    connection = await claim(svc, connection_id)
    if not connection:
        return
    try:
        tenant = await load_tenant(svc, connection["tenant_id"])
        connector = connectors.get(connection["kind"])
        secrets = json.loads(svc.vault.decrypt(connection["secret_enc"])) \
            if connection["secret_enc"] else {}
        ctx = connectors.SyncContext(
            schema=tenant["slug"], loader_role=tenants.loader_role(tenant["slug"]),
            warehouse_dsn=svc.settings.warehouse_database_url,
            pipelines_dir=str(Path(svc.settings.dlt_dir) / tenant["slug"]),
            table_prefix=connection["table_prefix"], connection_id=str(connection["id"]),
            state=json.loads(json.dumps(connection.get("sync_state") or {})))
        config = {**connection["config"], "_name": connection["name"]}
        secrets = await resolve_secrets(svc, connection["tenant_id"], connection["kind"],
                                        connection["config"], secrets)
        if connection["kind"] == "database" and connection["config"].get("mode", "live") == "live":
            detail = await register_live(svc, tenant, connection, secrets)
            await finish(svc, connection, "ok", detail)
            return
        if connection["kind"] == "database":
            detail = await sync_replica(svc, tenant, connection, secrets)
            await finish(svc, connection, "ok", detail)
            return
        for attempt in range(1, TRANSIENT_ATTEMPTS + 1):
            try:
                synced = await connector.sync(ctx, config, secrets)
                break
            except Exception as e:
                if not is_transient(e) or attempt == TRANSIENT_ATTEMPTS:
                    raise
                log.warning("sync %s attempt %d hit a network error, retrying: %s",
                            connection_id, attempt, e.__class__.__name__)
                await record(svc, connection["tenant_id"], "connection", "warning", "sync_retrying",
                             resource_id=connection["id"])
                await asyncio.sleep(3 * attempt)
        for table in synced:
            await register_table(svc, tenant, connection, table)
        async with svc.app_db.connection() as conn:     # fingerprints and cursors, for next time
            await conn.execute("UPDATE connections SET sync_state = %s WHERE id = %s",
                               (Jsonb(ctx.state), connection["id"]))
        same = sum(t.unchanged for t in synced)
        detail = (f"Synced {len(synced)} table{'s' if len(synced) != 1 else ''}"
                  + (f" ({same} unchanged since the last sync)." if same else ".")
                  if synced else "Connected, but there was no data to sync yet.")
        await finish(svc, connection, "ok", detail)
    except connectors.ConnectorError as e:
        await finish(svc, connection, "error", str(e))
    except Exception as e:
        if is_transient(e):
            log.warning("sync %s failed after %d network errors", connection_id, TRANSIENT_ATTEMPTS)
            await finish(svc, connection, "error", "The connection to the source dropped while "
                         "downloading. We'll try again in a few minutes.", retry_soon=True)
            return
        log.exception("sync %s failed", connection_id)
        await finish(svc, connection, "error",
                     f"The sync failed unexpectedly ({e.__class__.__name__}). We'll retry later.")


async def enqueue(svc: Services, connection: dict, priority: int) -> bool:
    """Puts a connection in the sync queue and shows it as queued in the UI."""
    if not svc.queue.enqueue(str(connection["id"]), str(connection["tenant_id"]), priority):
        return False
    # With separate workers, "due now" is how the request reaches them
    due_now = ", next_sync_at = now()" if getattr(svc.queue, "remote", False) else ""
    async with svc.app_db.connection() as conn:
        await conn.execute("UPDATE connections SET status = 'queued', detail = 'Waiting to sync…'"
                           + due_now + " WHERE id = %s AND status <> 'syncing'", (connection["id"],))
    return True


async def run_due_syncs(svc: Services) -> None:
    """Scheduler tick (every minute): queue everything that's due. Never blocks on syncs."""
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "SELECT id, tenant_id, status FROM connections WHERE next_sync_at <= now() "
            "AND status <> 'syncing' ORDER BY next_sync_at")
        due = await cur.fetchall()
    # Connections marked queued by an api ("Sync now" with separate workers) go first
    added = [c for c in due if await enqueue(svc, c, NOW if c["status"] == "queued" else SCHEDULED)]
    if added:
        log.info("queued %d scheduled sync(s); queue %s", len(added), svc.queue.stats())


async def timed_out(svc: Services, connection_id: str) -> None:
    async with svc.app_db.connection() as conn:
        c = await (await conn.execute("SELECT * FROM connections WHERE id = %s",
                                      (connection_id,))).fetchone()
    if c:
        await finish(svc, c, "error", f"The sync took longer than "
                     f"{svc.settings.sync_timeout_minutes} minutes and was stopped. It will retry "
                     "on schedule.", event="sync_timed_out")


async def reset_stuck(svc: Services) -> None:
    """On startup, a sync marked 'syncing' was interrupted by a restart."""
    async with svc.app_db.connection() as conn:
        await conn.execute("UPDATE connections SET status = 'error', detail = %s, "
                           "next_sync_at = now() WHERE status = 'syncing'",
                           ("The last sync was interrupted, so it will run again shortly.",))
        # The queue lives in memory; anything waiting before a restart is re-queued next tick
        await conn.execute("UPDATE connections SET next_sync_at = now() WHERE status = 'queued'")


async def drop_connection_tables(svc: Services, schema: str, prefix: str) -> None:
    async with svc.warehouse.connection() as conn:
        cur = await conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = %s AND "
            "(tablename = %s OR tablename LIKE %s)", (schema, prefix, prefix + "\\_%"))
        for r in await cur.fetchall():
            await conn.execute(sql.SQL("DROP TABLE IF EXISTS {} CASCADE").format(
                sql.Identifier(schema, r["tablename"])))
