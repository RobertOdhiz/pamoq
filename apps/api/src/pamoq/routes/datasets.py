"""Upload a file → preview → confirm → table in the tenant schema → a dashboard pamoq draws itself."""

import asyncio
import logging
import re
import uuid
from pathlib import Path
from typing import Annotated

import polars as pl
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from psycopg import sql
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from pamoq import (
    autodash,
    cleaning,
    dbconnect,
    ingest,
    layout,
    model_providers,
    planner,
    sources,
    sqlguard,
    tasks,
    tenants,
    titles,
)
from pamoq.config import Settings
from pamoq.deps import Services, current_user, load_tenant, services, workspace_owner
from pamoq.diagnostics import mark_card_failures, record

log = logging.getLogger(__name__)
router = APIRouter(prefix="/datasets", tags=["datasets"])
_background: set[asyncio.Task] = set()   # keeps fire-and-forget tasks alive

PUBLIC_FIELDS = ("id", "name", "table_name", "source", "status", "detail", "row_count",
                 "columns", "analysis", "cleaning", "analysis_columns", "created_at", "updated_at", "improving")


def public(ds: dict) -> dict:
    out = {k: ds[k] for k in PUBLIC_FIELDS}
    out["id"] = str(out["id"])
    out["has_dashboard"] = ds.get("dashboard") is not None
    out["connection_id"] = str(ds["connection_id"]) if ds.get("connection_id") else None
    return out


def upload_path(svc: Services, tenant_slug: str, upload_id: uuid.UUID) -> Path:
    return Path(svc.settings.uploads_dir) / tenant_slug / f"{upload_id}.parquet"


@router.get("/limits")
async def upload_limits(user: Annotated[dict, Depends(current_user)]) -> dict:
    return {"max_upload_mb": ingest.max_upload_bytes() // 2**20}


@router.post("/preview")
async def preview_upload(file: UploadFile, svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> dict:
    data = await file.read(ingest.max_upload_bytes() + 1)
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
        "suggested_name": " ".join(Path(file.filename or "My data").stem.replace("_", " ").replace("-", " ").split()).title(),
        "types": list(ingest.TYPES),
        **await asyncio.to_thread(cleaning.preview, df),
    }


class ColumnChoiceIn(BaseModel):
    include: bool = True
    label: str = Field(min_length=1, max_length=100)
    type: str
    clean: bool = True
    analyse: bool = True


class Confirm(BaseModel):
    upload_id: uuid.UUID
    name: str = Field(min_length=1, max_length=100)
    columns: list[ColumnChoiceIn] | None = None   # one per column, in file order
    remove_duplicates: bool = False


@router.post("", status_code=202)
async def create_dataset(body: Confirm,
                         svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> dict:
    path = upload_path(svc, user["tenant_slug"], body.upload_id)
    if not path.exists():
        raise HTTPException(404, "This upload has expired. Please upload the file again")
    raw = await asyncio.to_thread(pl.read_parquet, path)
    preview = await asyncio.to_thread(cleaning.preview, raw)
    if body.columns is None:  # accept everything as suggested
        choices = [cleaning.ColumnChoice(True, c["label"], c["type"], True) for c in preview["columns"]]
    else:
        choices = [cleaning.ColumnChoice(c.include, c.label, c.type, c.clean) for c in body.columns]
    try:
        _, columns = await asyncio.to_thread(cleaning.prepare, raw, choices, body.remove_duplicates)
    except ingest.IngestError as e:
        raise HTTPException(422, str(e)) from None

    async with svc.app_db.connection() as conn:
        cur = await conn.execute("SELECT table_name FROM datasets WHERE tenant_id = %s",
                                 (user["tenant_id"],))
        taken = {r["table_name"] for r in await cur.fetchall()}
        table = ingest.safe_identifier(body.name, taken, fallback="data")
        cur = await conn.execute(
            "INSERT INTO datasets (id, tenant_id, name, table_name, source, status, detail, columns, "
            "cleaning, analysis_columns) VALUES (%s, %s, %s, %s, 'upload', 'loading', "
            "'Saving your data', %s, %s, %s) RETURNING *",
            (uuid.uuid4(), user["tenant_id"], body.name.strip(), table,
             Jsonb([c.dict() for c in columns]),
             Jsonb(cleaning.report(preview, "upload", [ch.clean and ch.include for ch in choices],
                                   body.remove_duplicates)),
             _analysed_names(columns, body.columns)),
        )
        ds = await cur.fetchone()
    tasks.spawn(_limited(process_upload(svc, user["tenant_id"], ds["id"], path, choices, body.remove_duplicates), svc),
                f"upload {ds['id']}")
    return public(ds)


async def _limited(work, svc: Services):
    """Uploads are processed a few at a time: each holds the whole file in memory for a moment."""
    async with tasks.limit("processing", svc.settings.processing_concurrency):
        return await work


def _analysed_names(columns: list, choices: list | None) -> list[str] | None:
    """Final column names the user chose to analyse (None = all)."""
    if choices is None:
        return None
    kept = [c for c in choices if c.include]
    return [col.name for col, ch in zip(columns, kept, strict=True) if ch.analyse]


async def _update(svc: Services, dataset_id, **fields) -> None:
    sets = sql.SQL(", ").join(
        sql.SQL("{} = {}").format(sql.Identifier(k), sql.Placeholder(k)) for k in fields)
    async with svc.app_db.connection() as conn:
        await conn.execute(
            sql.SQL("UPDATE datasets SET {}, updated_at = now() WHERE id = {}").format(
                sets, sql.Placeholder("id")),
            {**fields, "id": dataset_id},
        )


async def fail_dataset(svc: Services, tenant_id, dataset_id, detail: str, *, build: bool) -> None:
    reference = uuid.uuid4()
    await _update(svc, dataset_id, status="error", detail=f"{detail} Reference: {reference}")
    await record(svc, tenant_id, "build" if build else "data", "error",
                 "dashboard_build_failed" if build else "upload_failed",
                 resource_id=dataset_id, reference=reference)


async def process_upload(svc: Services, tenant_id, dataset_id, path: Path,
                         choices: list, remove_duplicates: bool = False) -> None:
    """Background pipeline. Each step updates status so the UI can show progress."""
    building = False
    try:
        tenant = await load_tenant(svc, tenant_id)
        async with svc.app_db.connection() as conn:
            ds = await (await conn.execute("SELECT * FROM datasets WHERE id = %s",
                                           (dataset_id,))).fetchone()

        # 1. Apply the reviewed cleaning choices, then load into the tenant's schema
        raw = await asyncio.to_thread(pl.read_parquet, path)
        df, columns = await asyncio.to_thread(cleaning.prepare, raw, choices, remove_duplicates)
        typed, failed = await asyncio.to_thread(ingest.apply_types, df, columns)
        async with svc.warehouse.connection() as wh:
            rows = await ingest.load_table(wh, schema=tenant["slug"],
                                           owner_role=tenants.loader_role(tenant["slug"]),
                                           table=ds["table_name"], df=typed, columns=columns)
        note = ""
        if failed:
            parts = ", ".join(f"{n} in '{c}'" for c, n in list(failed.items())[:3])
            note = f" Some values couldn't be converted and were left empty ({parts})."
        if failed:
            await record(svc, tenant_id, "data", "warning", "values_could_not_be_converted",
                         resource_id=dataset_id, affected_count=sum(failed.values()))
        await _update(svc, dataset_id, status="analysing", row_count=rows,
                      detail="Analysing your columns" + note)

        # 2–3. Column analysis + starter dashboard (shared with connector syncs)
        building = True
        profiles = await asyncio.to_thread(autodash.profile, typed, columns)
        await publish_dataset(svc, tenant, ds, profiles, note)
    except ingest.IngestError as e:
        await fail_dataset(svc, tenant_id, dataset_id, str(e), build=building)
    except Exception as e:
        log.exception("dataset %s failed", dataset_id)
        await fail_dataset(svc, tenant_id, dataset_id,
                           f"Something went wrong while preparing your data ({e.__class__.__name__}).",
                           build=building)
    finally:
        path.unlink(missing_ok=True)


CHART_OF = {"scalar": "number", "line": "line", "bar": "bar", "row": "bar", "pie": "pie", "table": "table"}


def card_record(spec: autodash.CardSpec) -> dict:
    """A dashboard card as pamoq stores and draws it."""
    width = "full" if spec.size[0] >= 24 else "quarter" if spec.size[0] <= 6 else "half"
    return {"title": spec.name, "subtitle": spec.subtitle, "chart": CHART_OF.get(spec.display, "table"),
            "sql": spec.sql, "width": width}


async def publish_dataset(svc: Services, tenant: dict, ds: dict,
                          profiles: list[autodash.Profile], note: str = "") -> None:
    """Data is in the tenant schema → pamoq's rules build a dashboard in seconds → it's shown →
    the AI reads the columns and plans a better one in the background, which replaces it unless
    the person has already rearranged the dashboard. A slow or unavailable model never makes
    anyone wait: the rules' dashboard is complete on its own."""
    await _update(svc, ds["id"], status="analysing", detail="Understanding your columns" + note)
    selected = set(ds.get("analysis_columns") or [c["name"] for c in ds["columns"]])
    cols = [ingest.Column(c["name"], c["label"], c["type"]) for c in ds["columns"] if c["name"] in selected]
    if not cols:
        raise ingest.IngestError("Choose at least one column to analyse.")
    profiles = [p for p in profiles if p.name in selected]
    windows = True
    if ds.get("source") == "live":
        # Read where the data lives; only counts and ranges are kept (see sources.profile_columns)
        source = await sources.for_datasets(svc, tenant, [ds])
        profile = await source.profile_columns(ds["table_name"], cols)
        windows = source.engine != "mongodb"
    else:
        async with svc.warehouse.connection() as wh:
            profile = await planner.profile_columns(wh, tenant["slug"], ds["table_name"], cols)

    # 1. In seconds: the rules' dashboard, with rule-based titles
    specs, analysis = planner.rules_plan(profile, tenant["slug"], ds["table_name"], profiles, windows)
    await _name(svc.settings, specs, analysis, use_ai=False)
    await _update(svc, ds["id"], status="ready", analysis=Jsonb(analysis), improving=True,
                  dashboard=Jsonb([card_record(c) for c in specs]), detail=("Ready." + note).strip())
    await record(svc, tenant["id"], "build", "info", "dashboard_ready", resource_id=ds["id"])
    async with svc.app_db.connection() as conn:
        shown = await (await conn.execute("SELECT layout FROM datasets WHERE id = %s", (ds["id"],))).fetchone()
    from pamoq.routes.combined import detect_quietly  # local import: combined imports this module
    tasks.spawn(detect_quietly(svc, tenant["id"]), f"links {tenant['id']}")

    # 2. In the background: the AI's plan and chart names
    try:
        settings = await model_providers.for_tenant(svc, tenant["id"])
        async with svc.warehouse.connection() as wh:
            specs, analysis = await planner.plan_dataset(settings, wh, tenant["slug"], ds["table_name"],
                                                         cols, profiles, profile, windows=windows)
        if analysis.get("source") != "ai":
            await record(svc, tenant["id"], "build", "warning", "starter_dashboard_retained", resource_id=ds["id"])
            return
        await _name(settings, specs, analysis, use_ai=True)
        async with svc.app_db.connection() as conn:
            now = await (await conn.execute("SELECT layout FROM datasets WHERE id = %s", (ds["id"],))).fetchone()
        if not now:
            return                                   # deleted meanwhile
        # Blank or generic headers take the AI's name (e.g. "column" → "Order date")
        named = {a["name"]: a["display_name"] for a in analysis["columns"]}
        relabelled = [{**c, "label": named.get(c["name"]) or c["label"]}
                      if re.fullmatch(r"(column|unnamed)?[\s_:]*\d*", c["label"].strip().lower()) else c
                      for c in ds["columns"]]
        fields: dict = {"analysis": Jsonb(analysis), "columns": Jsonb(relabelled)}
        if shown and now["layout"] == shown["layout"]:   # not rearranged since: the AI's dashboard replaces it
            fields["dashboard"] = Jsonb([card_record(c) for c in specs])
        await _update(svc, ds["id"], **fields)
    except Exception:
        log.exception("AI refinement of %s failed; the rules' dashboard stays", ds["id"])
        await record(svc, tenant["id"], "build", "warning", "starter_dashboard_retained", resource_id=ds["id"])
    finally:
        await _update(svc, ds["id"], improving=False)


async def _name(settings: Settings, specs: list, analysis: dict, use_ai: bool) -> None:
    """Chart titles: checked AI names, or pamoq's rule-based ones (see titles.py)."""
    named = await titles.name_charts(settings, [{"title": c.name, "facts": c.facts} for c in specs],
                                     analysis.get("summary") or "", use_ai=use_ai)
    for spec, n in zip(specs, named, strict=True):
        if n:
            spec.name, spec.subtitle = n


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


async def rebuild(svc: Services, tenant_id, dataset_id) -> None:
    """Re-reads the columns with the AI and builds a fresh dashboard from the current data."""
    try:
        tenant = await load_tenant(svc, tenant_id)
        async with svc.app_db.connection() as conn:
            ds = await (await conn.execute("SELECT * FROM datasets WHERE id = %s",
                                           (dataset_id,))).fetchone()
        cols = [ingest.Column(c["name"], c["label"], c["type"]) for c in ds["columns"]]
        if ds.get("source") == "live":
            profiles = await (await sources.for_datasets(svc, tenant, [ds])).profile_sql(ds["table_name"], cols)
        else:
            async with svc.warehouse.connection() as wh:
                profiles = await autodash.profile_sql(wh, tenant["slug"], ds["table_name"], cols)
        await publish_dataset(svc, tenant, ds, profiles)
    except Exception as e:
        log.exception("rebuild of %s failed", dataset_id)
        await fail_dataset(svc, tenant_id, dataset_id,
                           f"Couldn't rebuild the dashboard ({e.__class__.__name__}).", build=True)


async def resume_interrupted(svc: Services) -> None:
    """On startup: a dataset left mid-build by a restart (deploy, crash, out of memory) would show a
    spinner forever. Data already saved is analysed again; an upload cut off before its rows were
    saved asks for the file again (the temporary copy may be gone)."""
    async with svc.app_db.connection() as conn:
        lost = await (await conn.execute(
            "UPDATE datasets SET status = 'error', detail = %s WHERE status = 'loading' RETURNING id, tenant_id",
            ("The upload was interrupted before it was saved. Please upload the file again.",))).fetchall()
        rows = await (await conn.execute(
            "SELECT id, tenant_id FROM datasets WHERE status IN ('analysing', 'building')")).fetchall()
    for r in lost:
        await record(svc, r["tenant_id"], "data", "error", "upload_interrupted", resource_id=r["id"])
    for r in rows:
        tasks.spawn(_limited(rebuild(svc, r["tenant_id"], r["id"]), svc), f"resume {r['id']}")
    if lost or rows:
        log.info("startup: %d interrupted upload(s) need the file again, %d dashboard(s) resumed", len(lost), len(rows))


class RebuildBody(BaseModel):
    columns: list[str] | None = None   # column names to analyse; None = keep the current choice


@router.post("/{dataset_id}/rebuild", status_code=202)
async def rebuild_dataset(dataset_id: uuid.UUID,
                          svc: Annotated[Services, Depends(services)],
                          user: Annotated[dict, Depends(current_user)],
                          body: RebuildBody | None = None) -> dict:
    ds = await _get_owned(svc, user, dataset_id)
    if ds["status"] not in ("ready", "error"):
        raise HTTPException(409, "This dataset is still being prepared")
    fields: dict = {"status": "analysing", "detail": "Understanding your columns"}
    if body and body.columns is not None:
        known = {c["name"] for c in ds["columns"]}
        chosen = [c for c in body.columns if c in known]
        if not chosen:
            raise HTTPException(422, "Choose at least one column to analyse.")
        fields["analysis_columns"] = chosen
    await _update(svc, ds["id"], **fields)
    tasks.spawn(_limited(rebuild(svc, user["tenant_id"], ds["id"]), svc), f"rebuild {ds['id']}")
    return {"ok": True}


class ColumnRename(BaseModel):
    name: str = Field(min_length=1, max_length=63)
    label: str = Field(min_length=1, max_length=100)


@router.patch("/{dataset_id}/columns")
async def rename_column(dataset_id: uuid.UUID, body: ColumnRename,
                        svc: Annotated[Services, Depends(services)],
                        user: Annotated[dict, Depends(current_user)]) -> dict:
    """Renames how a column is shown (and described to the AI). The stored column keeps its name, so
    saved questions and dashboards keep working. Use the original header to undo pamoq's renaming."""
    ds = await _get_owned(svc, user, dataset_id)
    label = " ".join(body.label.split())
    if body.name not in {c["name"] for c in ds["columns"]}:
        raise HTTPException(404, "Column not found")
    columns = [{**c, "label": label} if c["name"] == body.name else c for c in ds["columns"]]
    fields: dict = {"columns": Jsonb(columns)}
    if ds.get("analysis"):
        analysis = dict(ds["analysis"])
        analysis["columns"] = [{**a, "display_name": label} if a.get("name") == body.name else a
                               for a in analysis.get("columns", [])]
        fields["analysis"] = Jsonb(analysis)
    await _update(svc, ds["id"], **fields)
    return public(await _get_owned(svc, user, dataset_id))


async def dashboard_cards(svc: Services, ds: dict) -> list[dict]:
    """The dashboard's cards in the person's layout, without running them: starter cards, then pinned
    answers, each with its id, title, chart, size and hidden flag."""
    async with svc.app_db.connection() as conn:
        pinned = await (await conn.execute(
            "SELECT id, question, title, subtitle, chart, sql, view FROM questions WHERE dataset_id = %s AND pinned_at IS NOT NULL "
            "ORDER BY pinned_at", (ds["id"],))).fetchall()
    cards = [dict(c, id=layout.card_id(c["sql"]), pinned=False) for c in (ds.get("dashboard") or [])]
    cards += [{"id": str(q["id"]), "title": q["title"], "subtitle": q["subtitle"], "chart": q["chart"], "sql": q["sql"],
               "width": "quarter" if q["chart"] == "number" else "half", "pinned": True, "view": q["view"],
               "question": q["question"]} for q in pinned]
    return layout.apply(cards, ds.get("layout"))


@router.get("/{dataset_id}/dashboard")
async def dashboard(dataset_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                    user: Annotated[dict, Depends(current_user)]) -> dict:
    """The dashboard with fresh numbers: every card's query, checked by the SQL gates and run as the
    tenant's read-only role (nothing committed). Pinned answers follow the starter cards."""
    ds = await _get_owned(svc, user, dataset_id)
    if ds["status"] != "ready":
        raise HTTPException(409, "The dashboard isn't ready yet")
    tenant = await load_tenant(svc, user["tenant_id"])
    cards = await dashboard_cards(svc, ds)
    queries: list[str] = []
    for c in cards:
        try:
            queries.append(sqlguard.check(c["sql"], schema=tenant["slug"],
                                          allowed_tables={ds["table_name"]}).sql)
        except sqlguard.UnsafeSQL as e:
            queries.append("")
            c["error"] = str(e)
    to_run = [q for q in queries if q]
    try:
        source = await sources.for_datasets(svc, tenant, [ds])
        results = iter(await source.run_many(to_run) if to_run else [])
    except (sources.QueryError, dbconnect.DbError) as e:
        results = iter([str(e)] * len(to_run))
    out = []
    for c, q in zip(cards, queries, strict=True):
        card = {k: c.get(k) for k in ("id", "title", "custom_title", "subtitle", "chart", "width", "pinned", "hidden", "x", "y")}
        r = next(results) if q else c.get("error", "Not available")
        if isinstance(r, str):
            card |= {"columns": [], "rows": [], "error": r}
        else:
            card |= {"columns": [{"name": n, "kind": k} for n, k in zip(r.columns, r.types, strict=True)],
                     "rows": r.rows, "error": None}
        out.append(card)
    await mark_card_failures(svc, user["tenant_id"], out, resource_id=dataset_id)
    return {"cards": out, "needs_rebuild": ds.get("dashboard") is None}


@router.delete("/{dataset_id}", status_code=204)
async def delete_dataset(dataset_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(workspace_owner)]) -> None:
    ds = await _get_owned(svc, user, dataset_id)
    if ds["connection_id"]:
        raise HTTPException(409, "This data comes from a connection. Remove the connection to "
                                 "delete it, or it will come back on the next sync.")
    async with svc.warehouse.connection() as wh:
        await wh.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(
            sql.Identifier(user["tenant_slug"], ds["table_name"])))
    async with svc.app_db.connection() as conn:
        await conn.execute("DELETE FROM datasets WHERE id = %s", (dataset_id,))
