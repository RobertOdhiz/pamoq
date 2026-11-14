"""Upload a file → preview → confirm → table in the tenant schema → Metabase x-ray dashboard."""

import asyncio
import logging
import uuid
from pathlib import Path
from typing import Annotated

import polars as pl
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from psycopg import sql
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from pamoq import autodash, ingest, tenants
from pamoq.deps import Services, current_user, load_tenant, services
from pamoq.security import sign_dashboard_embed

log = logging.getLogger(__name__)
router = APIRouter(prefix="/datasets", tags=["datasets"])

SYNC_TIMEOUT_S = 180
PUBLIC_FIELDS = ("id", "name", "table_name", "source", "status", "detail", "row_count",
                 "columns", "created_at", "updated_at")


def public(ds: dict) -> dict:
    out = {k: ds[k] for k in PUBLIC_FIELDS}
    out["id"] = str(out["id"])
    out["has_dashboard"] = ds["metabase_dashboard_id"] is not None
    return out


def upload_path(svc: Services, tenant_slug: str, upload_id: uuid.UUID) -> Path:
    return Path(svc.settings.uploads_dir) / tenant_slug / f"{upload_id}.parquet"


@router.post("/preview")
async def preview_upload(file: UploadFile, svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> dict:
    data = await file.read(ingest.MAX_UPLOAD_BYTES + 1)
    try:
        df = await asyncio.to_thread(ingest.read_file, file.filename or "upload.csv", data)
    except ingest.IngestError as e:
        raise HTTPException(422, str(e)) from None
    upload_id = uuid.uuid4()
    path = upload_path(svc, user["tenant_slug"], upload_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(df.write_parquet, path)
    return {
        "upload_id": str(upload_id),
        "filename": file.filename,
        "suggested_name": Path(file.filename or "My data").stem.replace("_", " ").strip().title(),
        "types": list(ingest.TYPES),
        **ingest.preview(df),
    }


class Confirm(BaseModel):
    upload_id: uuid.UUID
    name: str = Field(min_length=1, max_length=100)
    types: list[str] | None = None  # one per column, in order; None = keep detected types


@router.post("", status_code=202)
async def create_dataset(body: Confirm, background: BackgroundTasks,
                         svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> dict:
    path = upload_path(svc, user["tenant_slug"], body.upload_id)
    if not path.exists():
        raise HTTPException(404, "This upload has expired. Please upload the file again")
    df = await asyncio.to_thread(pl.read_parquet, path)
    columns = ingest.describe(df)
    if body.types is not None:
        if len(body.types) != len(columns) or any(t not in ingest.TYPES for t in body.types):
            raise HTTPException(422, "Column types don't match the file")
        for col, t in zip(columns, body.types, strict=True):
            col.type = t

    async with svc.app_db.connection() as conn:
        cur = await conn.execute("SELECT table_name FROM datasets WHERE tenant_id = %s",
                                 (user["tenant_id"],))
        taken = {r["table_name"] for r in await cur.fetchall()}
        table = ingest.safe_identifier(body.name, taken, fallback="data")
        cur = await conn.execute(
            "INSERT INTO datasets (id, tenant_id, name, table_name, source, status, detail, columns) "
            "VALUES (%s, %s, %s, %s, 'upload', 'loading', 'Saving your data', %s) RETURNING *",
            (uuid.uuid4(), user["tenant_id"], body.name.strip(), table,
             Jsonb([c.dict() for c in columns])),
        )
        ds = await cur.fetchone()
    background.add_task(process_upload, svc, user["tenant_id"], ds["id"], path, columns)
    return public(ds)


async def _update(svc: Services, dataset_id, **fields) -> None:
    sets = sql.SQL(", ").join(
        sql.SQL("{} = {}").format(sql.Identifier(k), sql.Placeholder(k)) for k in fields)
    async with svc.app_db.connection() as conn:
        await conn.execute(
            sql.SQL("UPDATE datasets SET {}, updated_at = now() WHERE id = {}").format(
                sets, sql.Placeholder("id")),
            {**fields, "id": dataset_id},
        )


async def process_upload(svc: Services, tenant_id, dataset_id, path: Path,
                         columns: list[ingest.Column]) -> None:
    """Background pipeline. Each step updates status so the UI can show progress."""
    try:
        tenant = await load_tenant(svc, tenant_id)
        async with svc.app_db.connection() as conn:
            ds = await (await conn.execute("SELECT * FROM datasets WHERE id = %s",
                                           (dataset_id,))).fetchone()

        # 1. Load into the tenant's schema
        df = await asyncio.to_thread(pl.read_parquet, path)
        typed, failed = await asyncio.to_thread(ingest.apply_types, df, columns)
        async with svc.warehouse.connection() as wh:
            rows = await ingest.load_table(wh, schema=tenant["slug"],
                                           owner_role=tenants.loader_role(tenant["slug"]),
                                           table=ds["table_name"], df=typed, columns=columns)
        note = ""
        if failed:
            parts = ", ".join(f"{n} in '{c}'" for c, n in list(failed.items())[:3])
            note = f" Some values couldn't be converted and were left empty ({parts})."
        await _update(svc, dataset_id, status="analysing", row_count=rows,
                      detail="Analysing your columns" + note)

        # 2. Let Metabase discover and fingerprint the new table
        tenant = await tenants.ensure_metabase(svc.app_db, svc.metabase, svc.vault, tenant,
                                               svc.settings)
        db_id = tenant["metabase_database_id"]
        await svc.metabase.sync_schema(db_id)
        table_id = await _wait_for_table(svc, db_id, ds["table_name"])
        await _update(svc, dataset_id, status="building", metabase_table_id=table_id,
                      detail="Building your dashboard" + note)

        # 3. Starter dashboard from the column profile, saved to the tenant's collection
        profiles = await asyncio.to_thread(autodash.profile, typed, columns)
        specs = autodash.plan_cards(tenant["slug"], ds["table_name"], profiles)
        card_ids = [
            await svc.metabase.create_native_card(
                database_id=db_id, collection_id=tenant["metabase_collection_id"],
                name=c.name, display=c.display, sql=c.sql, settings=c.settings)
            for c in specs
        ]
        placed = [{"card_id": card_ids[p.pop("index")], **p} for p in autodash.layout(specs)]
        dash_id = await svc.metabase.create_dashboard(
            name=ds["name"], collection_id=tenant["metabase_collection_id"], cards=placed)
        await svc.metabase.enable_dashboard_embedding(dash_id)
        await _update(svc, dataset_id, status="ready", metabase_dashboard_id=dash_id,
                      detail=("Ready." + note).strip())
    except ingest.IngestError as e:
        await _update(svc, dataset_id, status="error", detail=str(e))
    except Exception as e:
        log.exception("dataset %s failed", dataset_id)
        await _update(svc, dataset_id, status="error",
                      detail=f"Something went wrong while preparing your data ({e.__class__.__name__}).")
    finally:
        path.unlink(missing_ok=True)


async def _wait_for_table(svc: Services, db_id: int, table_name: str) -> int:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SYNC_TIMEOUT_S
    resynced = False
    while loop.time() < deadline:
        for t in await svc.metabase.list_tables(db_id):
            if t["name"] == table_name and t.get("initial_sync_status") == "complete":
                return t["id"]
        await asyncio.sleep(2)
        if not resynced and loop.time() > deadline - SYNC_TIMEOUT_S / 2:
            await svc.metabase.sync_schema(db_id)  # nudge once if the first sync missed it
            resynced = True
    raise TimeoutError(f"Metabase did not finish analysing {table_name}")


@router.get("")
async def list_datasets(svc: Annotated[Services, Depends(services)],
                        user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM datasets WHERE tenant_id = %s ORDER BY created_at DESC",
            (user["tenant_id"],))
        return [public(d) for d in await cur.fetchall()]


async def _get_owned(svc: Services, user: dict, dataset_id: uuid.UUID) -> dict:
    async with svc.app_db.connection() as conn:
        cur = await conn.execute("SELECT * FROM datasets WHERE id = %s AND tenant_id = %s",
                                 (dataset_id, user["tenant_id"]))
        ds = await cur.fetchone()
    if not ds:
        raise HTTPException(404, "Dataset not found")
    return ds


@router.get("/{dataset_id}")
async def get_dataset(dataset_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                      user: Annotated[dict, Depends(current_user)]) -> dict:
    return public(await _get_owned(svc, user, dataset_id))


@router.get("/{dataset_id}/embed")
async def embed_dataset(dataset_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                        user: Annotated[dict, Depends(current_user)],
                        theme: str = "light") -> dict:
    ds = await _get_owned(svc, user, dataset_id)
    if not ds["metabase_dashboard_id"]:
        raise HTTPException(409, "The dashboard isn't ready yet")
    token = sign_dashboard_embed(svc.settings.metabase_embedding_secret.get_secret_value(),
                                 ds["metabase_dashboard_id"])
    frag = "bordered=false&titled=false" + ("&theme=night" if theme == "dark" else "")
    return {"url": f"{svc.settings.metabase_public_url}/embed/dashboard/{token}#{frag}"}


@router.delete("/{dataset_id}", status_code=204)
async def delete_dataset(dataset_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> None:
    ds = await _get_owned(svc, user, dataset_id)
    async with svc.warehouse.connection() as wh:
        await wh.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(
            sql.Identifier(user["tenant_slug"], ds["table_name"])))
    async with svc.app_db.connection() as conn:
        await conn.execute("DELETE FROM datasets WHERE id = %s", (dataset_id,))
    if ds["metabase_dashboard_id"]:
        try:
            await svc.metabase.request("PUT", f"/api/dashboard/{ds['metabase_dashboard_id']}",
                                       json={"archived": True})
        except Exception:  # noqa: BLE001 - cleanup is best effort
            log.warning("could not archive dashboard %s", ds["metabase_dashboard_id"])
