"""Link platforms: list available connectors, add/test a connection, sync, remove."""

import asyncio
import json
import logging
import uuid
from collections import defaultdict
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from pamoq import connectors, dbconnect, replica, request, sync
from pamoq.deps import Services, current_user, load_tenant, services, workspace_owner
from pamoq.ingest import safe_identifier
from pamoq.routes.google import resolve_secrets
from pamoq.schedule import DEFAULT as DEFAULT_SCHEDULE
from pamoq.schedule import Schedule, describe, parse
from pamoq.sync_queue import NOW

router = APIRouter(tags=["connections"])
log = logging.getLogger(__name__)
DashboardMode = Literal["grouped", "separate"]
DATASET_SUMMARY = "id, connection_id, name, status, table_name, row_count, detail, updated_at, improving"


def check_schedule(kind: str, config: dict, schedule) -> None:
    """Syncing every few minutes is for database replicas, which only read what changed."""
    if getattr(schedule, "minutes", None) and not (kind == "database" and config.get("mode") in ("replica", "copy")):
        raise HTTPException(422, "Syncing every few minutes is only available for database replicas. Choose hours.")


def public(c: dict, datasets: list[dict] | None = None, queue=None) -> dict:
    """Never includes secrets; only a hint like rk_live_…4f2a."""
    return {
        "queue_position": queue.position(str(c["id"])) if queue else None,
        "id": str(c["id"]), "kind": c["kind"], "name": c["name"],
        "dashboard_mode": c["config"].get("_dashboard_mode", "grouped"),
        "config": {k: v for k, v in c["config"].items() if not k.startswith("_")},
        "secret_hint": c["secret_hint"], "status": c["status"], "detail": c["detail"],
        "request_text": request.summary(c["config"]) if "request" in c["config"] else None,
        "database_text": dbconnect.summary(c["config"]) if c["kind"] == "database" else None,
        "schedule": c["schedule"], "schedule_text": describe(parse(c["schedule"])),
        "next_sync_at": c["next_sync_at"], "last_sync_at": c["last_sync_at"],
        "created_at": c["created_at"],
        "datasets": [{"id": str(d["id"]), "name": d["name"], "status": d["status"],
                      "table_name": d["table_name"], "row_count": d["row_count"],
                      "detail": d["detail"], "updated_at": d["updated_at"],
                      "improving": d["improving"]} for d in (datasets or [])],
    }


@router.get("/connectors")
async def catalog(user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    return [connectors.catalog_entry(c) for c in connectors.CONNECTORS.values()]


class NewConnection(BaseModel):
    kind: str
    name: str | None = Field(default=None, max_length=80)
    values: dict[str, Any] = Field(default_factory=dict)
    schedule: Schedule = Field(default_factory=lambda: DEFAULT_SCHEDULE)
    dashboard_mode: DashboardMode = "grouped"


@router.post("/connections/test")
async def test_connection(body: NewConnection, svc: Annotated[Services, Depends(services)],
                          user: Annotated[dict, Depends(workspace_owner)]) -> dict:
    try:
        c = connectors.get(body.kind)
        split = connectors.split_fields(c, body.values)
        secrets = await resolve_secrets(svc, user["tenant_id"], body.kind, split.config,
                                        split.secrets)
        return {"ok": True, "message": await c.test(split.config, secrets)}
    except connectors.ConnectorError as e:
        raise HTTPException(422, str(e)) from None


@router.post("/connections/sheet-tabs")
async def sheet_tabs(body: NewConnection, svc: Annotated[Services, Depends(services)],
                     user: Annotated[dict, Depends(workspace_owner)]) -> dict:
    """Every tab of a Google Sheet with whether it looks like data worth analysing (and why not).
    Reads at most 500 rows per tab; nothing is saved."""
    try:
        c = connectors.get("google_sheets")
        split = connectors.split_fields(c, body.values)
        secrets = await resolve_secrets(svc, user["tenant_id"], "google_sheets", split.config, split.secrets)
        title, infos = await c.tabs(split.config, secrets)
    except connectors.ConnectorError as e:
        raise HTTPException(422, str(e)) from None
    _, linked = c.parse_link(split.config.get("url", ""))
    return {"title": title, "linked_gid": linked, "tabs": [i.public() for i in infos]}


@router.post("/connections/db-tables")
async def db_tables(body: NewConnection, svc: Annotated[Services, Depends(services)],
                    user: Annotated[dict, Depends(workspace_owner)]) -> dict:
    """Connects (verified TLS), checks the account can only read, and lists the tables or
    collections it can see. Nothing is saved, and no rows are kept."""
    try:
        c = connectors.get("database")
        split = connectors.split_fields(c, body.values)
        tables = await c.tables(split.config, split.secrets)
    except connectors.ConnectorError as e:
        raise HTTPException(422, str(e)) from None
    return {"summary": dbconnect.summary(split.config), "tables": [t.public() for t in tables if t.columns]}


@router.post("/connections", status_code=201)
async def create_connection(body: NewConnection,
                            svc: Annotated[Services, Depends(services)],
                            user: Annotated[dict, Depends(workspace_owner)]) -> dict:
    try:
        c = connectors.get(body.kind)
        split = connectors.split_fields(c, body.values)
        split.config["_dashboard_mode"] = body.dashboard_mode
        if body.dashboard_mode == "separate" and body.kind == "google_sheets" and "tabs" in split.config:
            split.config["tabs"]["combine"] = False
        secrets = await resolve_secrets(svc, user["tenant_id"], body.kind, split.config,
                                        split.secrets)
        await c.test(split.config, secrets)  # never save a connection that doesn't work
        check_schedule(body.kind, split.config, body.schedule)
    except connectors.ConnectorError as e:
        raise HTTPException(422, str(e)) from None

    name = (body.name or "").strip() or c.title
    # A database password never gets a hint, not even its last characters
    secret_value = None if body.kind == "database" else next(iter(split.secrets.values()), None)
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "SELECT table_prefix FROM connections WHERE tenant_id = %s", (user["tenant_id"],))
        taken = {r["table_prefix"] for r in await cur.fetchall()}
        cur = await conn.execute("SELECT table_name FROM datasets WHERE tenant_id = %s",
                                 (user["tenant_id"],))
        taken |= {r["table_name"] for r in await cur.fetchall()}
        prefix = safe_identifier(name, taken, fallback="source")[:30]
        cur = await conn.execute(
            "INSERT INTO connections (id, tenant_id, kind, name, config, secret_enc, secret_hint, "
            "table_prefix, schedule) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
            (uuid.uuid4(), user["tenant_id"], body.kind, name, Jsonb(split.config),
             svc.vault.encrypt(json.dumps(split.secrets)) if split.secrets else None,
             connectors.secret_hint(secret_value) if secret_value else None,
             prefix, Jsonb(body.schedule.model_dump())))
        created = await cur.fetchone()
    await sync.enqueue(svc, created, NOW)
    return public(created, queue=svc.queue)


async def _owned(svc: Services, user: dict, connection_id: uuid.UUID) -> dict:
    async with svc.app_db.connection() as conn:
        cur = await conn.execute("SELECT * FROM connections WHERE id = %s AND tenant_id = %s",
                                 (connection_id, user["tenant_id"]))
        c = await cur.fetchone()
    if not c:
        raise HTTPException(404, "Connection not found")
    return c


@router.get("/connections")
async def list_connections(svc: Annotated[Services, Depends(services)],
                           user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    async with svc.app_db.connection() as conn:
        cs = await (await conn.execute(
            "SELECT * FROM connections WHERE tenant_id = %s ORDER BY created_at DESC",
            (user["tenant_id"],))).fetchall()
        ds = await (await conn.execute(
            f"SELECT {DATASET_SUMMARY} FROM datasets WHERE tenant_id = %s AND connection_id IS NOT NULL "
            "ORDER BY name", (user["tenant_id"],))).fetchall()
    by_connection = defaultdict(list)
    for d in ds:
        by_connection[d["connection_id"]].append(d)
    return [public(c, by_connection[c["id"]], svc.queue) for c in cs]


@router.get("/connections/{connection_id}")
async def get_connection(connection_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> dict:
    c = await _owned(svc, user, connection_id)
    async with svc.app_db.connection() as conn:
        ds = await (await conn.execute(
            f"SELECT {DATASET_SUMMARY} FROM datasets WHERE tenant_id = %s AND connection_id = %s ORDER BY name",
            (user["tenant_id"], c["id"]))).fetchall()
    return public(c, ds, svc.queue)


@router.post("/connections/{connection_id}/sync", status_code=202)
async def sync_now(connection_id: uuid.UUID,
                   svc: Annotated[Services, Depends(services)],
                   user: Annotated[dict, Depends(workspace_owner)]) -> dict:
    c = await _owned(svc, user, connection_id)
    if svc.queue.is_running(str(c["id"])) or c["status"] == "syncing":
        raise HTTPException(409, "A sync is already running")
    await sync.enqueue(svc, c, NOW)  # clicks go ahead of scheduled syncs
    return {"ok": True, "queue_position": svc.queue.position(str(c["id"]))}


class UpdateConnection(BaseModel):
    schedule: Schedule | None = None
    dashboard_mode: DashboardMode | None = None


@router.patch("/connections/{connection_id}")
async def update_connection(connection_id: uuid.UUID, body: UpdateConnection,
                            svc: Annotated[Services, Depends(services)],
                            user: Annotated[dict, Depends(workspace_owner)]) -> dict:
    c = await _owned(svc, user, connection_id)
    if body.schedule is not None:
        check_schedule(c["kind"], c["config"], body.schedule)
        tenant = await load_tenant(svc, user["tenant_id"])
        c["schedule"] = body.schedule.model_dump()
        nxt = sync.next_sync(c, tenant["timezone"], c["last_sync_at"])
    async with svc.app_db.connection() as conn:
        if body.schedule is not None:
            cur = await conn.execute(
                "UPDATE connections SET schedule = %s, next_sync_at = %s WHERE id = %s RETURNING *",
                (Jsonb(c["schedule"]), nxt, connection_id))
            c = await cur.fetchone()
        if body.dashboard_mode is not None:
            cur = await conn.execute(
                "UPDATE connections SET config = config || %s WHERE id = %s RETURNING *",
                (Jsonb({"_dashboard_mode": body.dashboard_mode}), connection_id))
            c = await cur.fetchone()
        if not c:
            raise HTTPException(404, "Connection not found")
        return public(c, queue=svc.queue)


@router.delete("/connections/{connection_id}", status_code=204)
async def delete_connection(connection_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                            user: Annotated[dict, Depends(workspace_owner)]) -> None:
    """Removes the connection, its stored key, its tables and the datasets built on them."""
    c = await _owned(svc, user, connection_id)
    if svc.queue.is_running(str(c["id"])) or c["status"] == "syncing":
        raise HTTPException(409, "Wait for the current sync to finish, then try again")
    await _release_change_log(svc, c)
    await sync.drop_connection_tables(svc, user["tenant_slug"], c["table_prefix"])
    # dlt's state for this connection (cursors, schemas): useless once the connection is gone
    import shutil
    from pathlib import Path
    shutil.rmtree(Path(svc.settings.dlt_dir) / user["tenant_slug"] / f"c_{str(c['id']).replace('-', '')}",
                  ignore_errors=True)
    async with svc.app_db.connection() as conn:
        await conn.execute("DELETE FROM connections WHERE id = %s", (c["id"],))


async def _release_change_log(svc: Services, c: dict) -> None:
    """A PostgreSQL replica holds a replication slot on the source; left behind, it would make the
    server keep change history for nobody. Best effort: if the database can't be reached, the docs
    explain how to drop the slot by hand (its name is pamoq_ followed by the connection id)."""
    config = c["config"]
    if c["kind"] != "database" or config.get("mode") not in ("replica", "copy") or not config.get("change_log") \
            or config.get("engine") != "postgres" or not c["secret_enc"]:
        return
    try:
        secrets = json.loads(svc.vault.decrypt(c["secret_enc"]))
        src = replica.source_for(connectors.get("database").engine(config, secrets))
        await asyncio.wait_for(src.drop_slot(replica.slot_name(c["id"])), timeout=20)
    except Exception as e:  # noqa: BLE001 - removing the connection must still work
        log.warning("couldn't drop replication slot for %s: %s", c["id"], e.__class__.__name__)
