"""For people who write their own SQL: the table structure, checking, suggestions and running, plus
saving how each chart and dashboard is shown."""

import logging
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from pamoq import ask, model_providers, sources, sqlwork
from pamoq.deps import Services, current_user, load_tenant, services
from pamoq.routes.combined import _allowed_joins, _links, _ready_datasets
from pamoq.routes.datasets import _get_owned
from pamoq.routes.questions import _owned_question
from pamoq.routes.questions import public as public_question

log = logging.getLogger(__name__)
router = APIRouter(tags=["sql"])

SAMPLE_ROWS = 5


async def _live(svc: Services, user: dict, dataset_id: uuid.UUID | None):
    """When the SQL editor is opened on a live database's dataset: that database's tables and source."""
    if not dataset_id:
        return None
    ds = await _get_owned(svc, user, dataset_id)
    if ds.get("source") != "live":
        return None
    tenant = await load_tenant(svc, user["tenant_id"])
    try:
        source = await sources.for_datasets(svc, tenant, [ds])
    except sources.QueryError as e:
        raise HTTPException(409, str(e)) from None
    datasets = {str(d["id"]): d for d in source.tables.values() if d["status"] == "ready"}
    return datasets, tenant, set(source.tables), set(), source


@router.get("/schema")
async def schema(svc: Annotated[Services, Depends(services)],
                 user: Annotated[dict, Depends(current_user)], dataset_id: uuid.UUID | None = None) -> list[dict]:
    """Every table in the workspace (or, for a live database, in that database): columns, types,
    pamoq's reading, whether each is analysed, and a few sample rows. Hidden columns are included but
    flagged, so people decide whether to look."""
    live = await _live(svc, user, dataset_id)
    datasets = live[0] if live else await _ready_datasets(svc, user["tenant_id"])
    tenant = await load_tenant(svc, user["tenant_id"])
    def ident(x: str) -> str:
        return '"' + x.replace('"', '""') + '"'
    if live:
        queries = [f"SELECT {', '.join(f'{ident(c['name'])} AS {ident(c['name'])}' for c in d['columns'])} "
                   f"FROM {ident(tenant['slug'])}.{ident(d['table_name'])} LIMIT {SAMPLE_ROWS}" for d in datasets.values()]
        samples = await live[4].run_many(queries) if queries else []
    else:
        queries = [f"SELECT * FROM {ident(tenant['slug'])}.{ident(d['table_name'])} LIMIT {SAMPLE_ROWS}"
                   for d in datasets.values()]
        samples = await ask.run_many_readonly(ask.reader_conninfo(svc.settings, svc.vault, tenant), queries) if queries else []
    out = []
    for d, sample in zip(datasets.values(), samples, strict=True):
        roles = {c["name"]: c for c in (d.get("analysis") or {}).get("columns", [])}
        analysed = set(d.get("analysis_columns") or [c["name"] for c in d["columns"]])
        out.append({
            "dataset_id": str(d["id"]), "name": d["name"], "table": d["table_name"], "rows": d["row_count"],
            "columns": [{"name": c["name"], "label": c["label"], "type": c["type"],
                         "role": (roles.get(c["name"]) or {}).get("role"), "analysed": c["name"] in analysed}
                        for c in d["columns"]],
            "sample": None if isinstance(sample, str) else {"columns": sample.columns, "rows": sample.rows},
        })
    return out


class SqlIn(BaseModel):
    sql: str = Field(min_length=1, max_length=20_000)
    dataset_id: uuid.UUID | None = None     # where a run is saved; any workspace table can be queried
    source_dataset_id: uuid.UUID | None = None  # source context for a workspace-wide query
    title: str | None = Field(default=None, max_length=120)


async def _context(svc: Services, user: dict, dataset_id: uuid.UUID | None = None):
    live = await _live(svc, user, dataset_id)
    if live:
        return live
    datasets = await _ready_datasets(svc, user["tenant_id"])
    tenant = await load_tenant(svc, user["tenant_id"])
    confirmed = await _links(svc, user["tenant_id"], "confirmed")
    tables = {d["table_name"] for d in datasets.values()}
    return datasets, tenant, tables, _allowed_joins(confirmed, datasets), None


@router.post("/sql/check")
async def check_sql(body: SqlIn, svc: Annotated[Services, Depends(services)],
                    user: Annotated[dict, Depends(current_user)]) -> dict:
    """Never runs the query: safety rules, then PostgreSQL plans it (EXPLAIN) to find errors with
    their exact line and column."""
    _, tenant, tables, joins, source = await _context(svc, user, body.source_dataset_id or body.dataset_id)
    result, _ = await sqlwork.check(ask.reader_conninfo(svc.settings, svc.vault, tenant), body.sql,
                                    tenant["slug"], tables, joins, source)
    return result.public()


@router.post("/sql/suggest")
async def suggest_sql(body: SqlIn, svc: Annotated[Services, Depends(services)],
                      user: Annotated[dict, Depends(current_user)]) -> dict:
    datasets, tenant, tables, joins, source = await _context(svc, user, body.source_dataset_id or body.dataset_id)
    conninfo = ask.reader_conninfo(svc.settings, svc.vault, tenant)
    result, _ = await sqlwork.check(conninfo, body.sql, tenant["slug"], tables, joins, source)
    described = await (source.describe(list(datasets.values())) if source
                       else ask.describe_tables(conninfo, tenant["slug"], list(datasets.values())))
    settings = None
    try:
        settings = await model_providers.for_tenant(svc, user["tenant_id"])
        out = await sqlwork.suggest(settings, described, body.sql, valid=result.ok)
    except Exception as e:  # noqa: BLE001
        if getattr(settings, "_linked_model", None) is not None:
            log.info("workspace model rejected SQL suggestions; trying platform AI: %s", e.__class__.__name__)
            try:
                out = await sqlwork.suggest(svc.settings, described, body.sql, valid=result.ok)
            except Exception as fallback_error:  # noqa: BLE001
                log.info("platform SQL suggestions unavailable: %s", fallback_error.__class__.__name__)
                raise HTTPException(503, "The connected AI provider rejected this suggestion request. The SQL check still applies; try another AI provider in Settings.") from None
        else:
            log.info("sql suggestions unavailable: %s", e.__class__.__name__)
            raise HTTPException(503, "The AI provider rejected this suggestion request. The SQL check still applies; try another AI provider in Settings.") from None
    return {**result.public(), "suggestions": [s.model_dump() for s in out.suggestions],
            "improved_sql": out.improved_sql}


def _guess_chart(r: ask.Result) -> str:
    if "date" in r.types and "number" in r.types:
        return ask.fit_chart("line", r)
    return ask.fit_chart("bar", r)


@router.post("/sql/run")
async def run_sql(body: SqlIn, svc: Annotated[Services, Depends(services)],
                  user: Annotated[dict, Depends(current_user)]) -> dict:
    """Checks, then runs as the read-only role in a transaction that is always rolled back. The run is
    saved like an answer, so it can be re-opened, charted any way and pinned."""
    _, tenant, tables, joins, source = await _context(svc, user, body.source_dataset_id or body.dataset_id)
    ds = await _get_owned(svc, user, body.dataset_id) if body.dataset_id else None
    conninfo = ask.reader_conninfo(svc.settings, svc.vault, tenant)
    result, checked = await sqlwork.check(conninfo, body.sql, tenant["slug"], tables, joins, source)
    if not result.ok or not checked:
        raise HTTPException(422, {"message": "Fix the problems first.", **result.public()})
    try:
        r = await (source.run(checked.sql) if source else ask.run_readonly(conninfo, checked.sql))
    except Exception as e:  # noqa: BLE001 - e.g. timeouts or division by zero at run time
        msg = getattr(getattr(e, "diag", None), "message_primary", None) or str(e).splitlines()[0]
        raise HTTPException(422, {"message": f"The database stopped the query: {msg}", "ok": False, "problems": []}) from None
    columns = [{"name": c, "kind": k} for c, k in zip(r.columns, r.types, strict=True)]
    title = (body.title or "").strip() or "Your query"
    summary = f"{len(r.rows):,} row{'s' if len(r.rows) != 1 else ''} in {r.ms} ms."
    checks = [{"agent": "Safety gates", "status": "passed", "note": "One read-only SELECT on your tables only."},
              {"agent": "Dry run", "status": "passed", "note": "Valid against your tables."},
              {"agent": "Executor", "status": "passed", "note": f"{len(r.rows):,} row(s), read-only, rolled back, {r.ms} ms."}]
    async with svc.app_db.connection() as conn:
        q = await (await conn.execute(
            """INSERT INTO questions (id, tenant_id, user_id, dataset_id, question, title, summary,
                 explanation, sql, chart, columns, attempts, seconds, model, checks)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1,%s,'sql',%s) RETURNING *""",
            (uuid.uuid4(), tenant["id"], user["id"], ds["id"] if ds else None, body.sql.strip()[:500], title,
             summary, "Written by you.", checked.original, _guess_chart(r), Jsonb(columns),
             round(r.ms / 1000, 2), Jsonb(checks)))).fetchone()
    return {**public_question(q, r.rows[:ask.UI_ROWS]), "problems": [p for p in result.public()["problems"]]}


# --- How things are shown ---------------------------------------------------------------------------

class View(BaseModel):
    chart: Literal["number", "bar", "line", "pie", "table"] | None = None
    x: str | None = Field(default=None, max_length=100)
    y: list[str] | None = Field(default=None, max_length=10)


@router.put("/questions/{question_id}/view")
async def save_view(question_id: uuid.UUID, body: View, svc: Annotated[Services, Depends(services)],
                    user: Annotated[dict, Depends(current_user)]) -> dict:
    q = await _owned_question(svc, user, question_id)
    async with svc.app_db.connection() as conn:
        q = await (await conn.execute("UPDATE questions SET view = %s WHERE id = %s RETURNING *",
                                      (Jsonb(body.model_dump(exclude_none=True)), q["id"]))).fetchone()
    return public_question(q)


class CardLayout(View):
    hidden: bool = False
    title: str | None = Field(default=None, max_length=80)    # the person's own title for the card
    width: Literal["quarter", "half", "full"] | None = None


class Layout(BaseModel):
    order: list[str] = Field(default_factory=list, max_length=200)
    cards: dict[str, CardLayout] = Field(default_factory=dict)


@router.put("/datasets/{dataset_id}/layout")
async def save_dataset_layout(dataset_id: uuid.UUID, body: Layout,
                              svc: Annotated[Services, Depends(services)],
                              user: Annotated[dict, Depends(current_user)]) -> dict:
    ds = await _get_owned(svc, user, dataset_id)
    value = Jsonb(body.model_dump(exclude_none=True)) if (body.order or body.cards) else None
    async with svc.app_db.connection() as conn:
        await conn.execute("UPDATE datasets SET layout = %s WHERE id = %s", (value, ds["id"]))
    return {"ok": True}


@router.put("/across/layout")
async def save_combined_layout(body: Layout, svc: Annotated[Services, Depends(services)],
                               user: Annotated[dict, Depends(current_user)]) -> dict:
    value = Jsonb(body.model_dump(exclude_none=True)) if (body.order or body.cards) else None
    async with svc.app_db.connection() as conn:
        await conn.execute("UPDATE tenants SET combined_layout = %s WHERE id = %s", (value, user["tenant_id"]))
    return {"ok": True}
