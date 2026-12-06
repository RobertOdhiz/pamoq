"""Working across datasets: how they link, questions over all of them, side-by-side comparisons, and
a combined dashboard of pinned answers."""

import logging
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from pamoq import (
    agents,
    ask,
    commands,
    compare,
    explain,
    layout,
    links,
    model_providers,
    sqlguard,
    titles,
)
from pamoq.deps import Services, current_user, load_tenant, services
from pamoq.diagnostics import mark_card_failures, record
from pamoq.routes.questions import public as public_question

log = logging.getLogger(__name__)
router = APIRouter(tags=["combined"])


async def _ready_datasets(svc: Services, tenant_id) -> dict[str, dict]:
    async with svc.app_db.connection() as conn:
        rows = await (await conn.execute(
            "SELECT * FROM datasets WHERE tenant_id = %s AND status = 'ready' ORDER BY created_at",
            (tenant_id,))).fetchall()
    # Live databases are read where they are, so they can't be joined with pamoq's tables
    return {str(d["id"]): d for d in rows if d.get("source") != "live"}


async def _links(svc: Services, tenant_id, status: str | None = None) -> list[dict]:
    q = "SELECT * FROM dataset_links WHERE tenant_id = %s"
    args: list = [tenant_id]
    if status:
        q += " AND status = %s"
        args.append(status)
    async with svc.app_db.connection() as conn:
        return await (await conn.execute(q + " ORDER BY kind, match_pct DESC", args)).fetchall()


def _allowed_joins(confirmed: list[dict], datasets: dict[str, dict]) -> set:
    out = set()
    for k in confirmed:
        a, b = datasets.get(str(k["left_dataset"])), datasets.get(str(k["right_dataset"]))
        if a and b and k["kind"] == "key":
            out.add(sqlguard.JoinKey({(a["table_name"], k["left_column"]), (b["table_name"], k["right_column"])}))
    return out


# --- Links ------------------------------------------------------------------------------------------

def _label(ds: dict | None, column: str) -> str:
    if not ds:
        return column
    return next((c["label"] for c in ds["columns"] if c["name"] == column), column)


@router.get("/links")
async def list_links(svc: Annotated[Services, Depends(services)],
                     user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    datasets = await _ready_datasets(svc, user["tenant_id"])
    out = []
    for k in await _links(svc, user["tenant_id"]):
        a, b = datasets.get(str(k["left_dataset"])), datasets.get(str(k["right_dataset"]))
        if not a or not b:
            continue
        out.append({
            "id": str(k["id"]), "kind": k["kind"], "status": k["status"], "plausible": k["plausible"],
            "description": k["description"], "match_pct": k["match_pct"], "matched": k["matched"],
            "normalise": k["normalise"],
            "left": {"dataset_id": str(a["id"]), "dataset": a["name"], "column": k["left_column"],
                     "label": _label(a, k["left_column"])},
            "right": {"dataset_id": str(b["id"]), "dataset": b["name"], "column": k["right_column"],
                      "label": _label(b, k["right_column"])},
        })
    return out


@router.post("/links/detect")
async def detect_links(svc: Annotated[Services, Depends(services)],
                       user: Annotated[dict, Depends(current_user)]) -> dict:
    tenant = await load_tenant(svc, user["tenant_id"])
    settings = await model_providers.for_tenant(svc, user["tenant_id"])
    async with svc.app_db.connection() as app, svc.warehouse.connection() as wh:
        found = await links.detect(settings, app, wh, tenant)
    return {"found": found}


async def detect_quietly(svc: Services, tenant_id) -> None:
    """After a dataset is ready: look for links in the background; never fails the import."""
    try:
        tenant = await load_tenant(svc, tenant_id)
        settings = await model_providers.for_tenant(svc, tenant_id)
        async with svc.app_db.connection() as app, svc.warehouse.connection() as wh:
            await links.detect(settings, app, wh, tenant)
    except Exception:
        log.exception("link detection failed for tenant %s", tenant_id)


class LinkDecision(BaseModel):
    status: Literal["confirmed", "rejected", "suggested"]


@router.post("/links/{link_id}")
async def decide_link(link_id: uuid.UUID, body: LinkDecision,
                      svc: Annotated[Services, Depends(services)],
                      user: Annotated[dict, Depends(current_user)]) -> dict:
    async with svc.app_db.connection() as conn:
        row = await (await conn.execute(
            "UPDATE dataset_links SET status = %s, decided_at = now() WHERE id = %s AND tenant_id = %s "
            "RETURNING id", (body.status, link_id, user["tenant_id"]))).fetchone()
    if not row:
        raise HTTPException(404, "Link not found")
    return {"ok": True}


# --- Questions across datasets -----------------------------------------------------------------------

class AskBody(BaseModel):
    question: str = Field(min_length=3, max_length=500)


async def _save(svc: Services, tenant: dict, user: dict, question: str, title: str, summary: str,
                explanation: str, sql: str, chart: str, columns: list, rounds: int, seconds: float,
                model: str, checks: list, subtitle: str | None = None) -> dict:
    async with svc.app_db.connection() as conn:
        return await (await conn.execute(
            """INSERT INTO questions (id, tenant_id, user_id, dataset_id, question, title, subtitle, summary,
                 explanation, sql, chart, columns, attempts, seconds, model, checks)
               VALUES (%s,%s,%s,NULL,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (uuid.uuid4(), tenant["id"], user["id"], question, title, subtitle, summary, explanation, sql,
             chart, Jsonb(columns), rounds, seconds, model, Jsonb(checks)))).fetchone()


async def combined_cards(svc: Services, tenant: dict) -> list[dict]:
    """The combined dashboard's cards in the person's layout, without running them."""
    async with svc.app_db.connection() as conn:
        pinned = await (await conn.execute(
            "SELECT id, question, title, chart, view FROM questions WHERE tenant_id = %s AND dataset_id IS NULL "
            "AND pinned_at IS NOT NULL ORDER BY pinned_at", (tenant["id"],))).fetchall()
    return layout.apply([{"id": str(q["id"]), "title": q["title"], "chart": q["chart"], "view": q["view"], "question": q["question"],
                          "width": "quarter" if q["chart"] == "number" else "half"} for q in pinned],
                        tenant.get("combined_layout"))


@router.post("/across/ask")
async def ask_across(body: AskBody, svc: Annotated[Services, Depends(services)],
                     user: Annotated[dict, Depends(current_user)]) -> dict:
    from pamoq.routes.questions import (  # local import: questions imports datasets
        run_command,
        save_answer,
    )

    datasets = await _ready_datasets(svc, user["tenant_id"])
    if not datasets:
        raise HTTPException(409, "Add some data first.")
    tenant = await load_tenant(svc, user["tenant_id"])
    confirmed = await _links(svc, user["tenant_id"], "confirmed")
    links_text = links.describe_for_ai(confirmed, datasets)
    joins = _allowed_joins(confirmed, datasets)
    text = body.question.strip()
    route = commands.route(text)
    if route.kind == "change":
        async def save_layout(value: dict) -> None:
            async with svc.app_db.connection() as conn:
                await conn.execute("UPDATE tenants SET combined_layout = %s WHERE id = %s", (Jsonb(value), tenant["id"]))
        return await run_command(svc, tenant, user, text, await combined_cards(svc, tenant),
                                 tenant.get("combined_layout"), list(datasets.values()), None, save_layout,
                                 links_text, joins)
    settings = await model_providers.for_tenant(svc, user["tenant_id"])
    try:
        out = await agents.answer(settings, svc.vault, tenant, list(datasets.values()), route.question,
                                  links_text=links_text, allowed_joins=joins)
    except agents.Failed:
        raise HTTPException(422, explain.explain(text, None, list(datasets.values()))) from None
    pin = route.pin
    q = await save_answer(svc, tenant, user, None, text, out, route.chart, pin)
    if out.warning:
        await record(svc, user["tenant_id"], "analysis", "warning", "answer_verification_incomplete",
                     elapsed_ms=round(out.seconds * 1000))
    note = explain.substitution_note(text, list(datasets.values()))
    return {**public_question(q, out.result.rows), "warning": out.warning, "note": note, "pinned_now": pin}


@router.get("/across/questions")
async def across_questions(svc: Annotated[Services, Depends(services)],
                           user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    async with svc.app_db.connection() as conn:
        rows = await (await conn.execute(
            "SELECT * FROM questions WHERE tenant_id = %s AND dataset_id IS NULL ORDER BY created_at DESC LIMIT 30",
            (user["tenant_id"],))).fetchall()
    return [public_question(q) for q in rows]


@router.delete("/across/questions")
async def clear_across_questions(svc: Annotated[Services, Depends(services)],
                                 user: Annotated[dict, Depends(current_user)]) -> dict:
    """Clears workspace-wide question history. Pinned answers stay on the combined dashboard."""
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "DELETE FROM questions WHERE tenant_id = %s AND dataset_id IS NULL AND pinned_at IS NULL",
            (user["tenant_id"],))
    return {"cleared": cur.rowcount}


# --- Side-by-side comparison --------------------------------------------------------------------------

def _compare_summary(by: str, rows: list[list], relative: bool = False) -> str:
    if relative:
        return ("These datasets measure different things, so each is shown as its share of its own total: "
                "compare the shapes, not the heights.")
    if rows and len(rows[0]) == 3 and by == "total":
        return "; ".join(f"{r[0]}: {float(r[2] or 0):,.0f} ({str(r[1]).lower()})" for r in rows) + "."
    totals: dict[str, float] = {}
    for r in rows:
        name, value = (r[0], r[1]) if by == "total" else (r[1], r[2])
        totals[str(name)] = totals.get(str(name), 0) + float(value or 0)
    if not totals:
        return "There is no data to compare."
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
    lead, top = ranked[0]
    if all(abs(v - top) < 0.005 for _, v in ranked):
        return f"They're the same: {top:,.0f} each" + {"month": " across all months.", "category": " across the groups shown."}.get(by, ".")
    rest = ", ".join(f"{n} {v:,.0f}" for n, v in ranked[1:])
    span = {"month": " across all months", "category": " across the groups shown"}.get(by, "")
    return f"{lead} is highest with {top:,.0f}{span}; {rest}."


@router.post("/across/compare")
async def compare_datasets(body: compare.CompareIn, svc: Annotated[Services, Depends(services)],
                           user: Annotated[dict, Depends(current_user)]) -> dict:
    datasets = await _ready_datasets(svc, user["tenant_id"])
    tenant = await load_tenant(svc, user["tenant_id"])
    try:
        built = compare.build(body, datasets, tenant["slug"])
    except compare.CompareError as e:
        raise HTTPException(422, str(e)) from None
    tables = {d["table_name"] for d in datasets.values()}
    checked = sqlguard.check(built.sql, schema=tenant["slug"], allowed_tables=tables)
    sqlguard.check_joins(built.sql, set())
    result = await ask.run_readonly(ask.reader_conninfo(svc.settings, svc.vault, tenant), checked.sql)
    columns = [{"name": c, "kind": k} for c, k in zip(result.columns, result.types, strict=True)]
    checks = [{"agent": "Safety gates", "status": "passed", "note": "Written by pamoq; one read-only SELECT."},
              {"agent": "Executor", "status": "passed",
               "note": f"{len(result.rows):,} row(s), read-only, rolled back, {result.ms} ms."}]
    explanation = ("Each dataset was totalled on its own and the totals were placed side by side; "
                   "no rows were joined, so nothing is double counted.")
    settings = await model_providers.for_tenant(svc, user["tenant_id"])
    named = (await titles.name_charts(settings, [{"title": built.title, "facts": built.facts}]))[0]
    title, subtitle = named or (built.title, None)
    q = await _save(svc, tenant, user, built.question, title, _compare_summary(body.by, result.rows, built.relative),
                    explanation, checked.original, built.chart, columns, 1, round(result.ms / 1000, 1),
                    "compare", checks, subtitle)
    return public_question(q, result.rows[:ask.UI_ROWS])


# --- Combined dashboard ------------------------------------------------------------------------------

@router.get("/across/dashboard")
async def across_dashboard(svc: Annotated[Services, Depends(services)],
                           user: Annotated[dict, Depends(current_user)]) -> dict:
    """Pinned answers that span datasets, re-run with fresh numbers through the same gates."""
    datasets = await _ready_datasets(svc, user["tenant_id"])
    tenant = await load_tenant(svc, user["tenant_id"])
    allowed = _allowed_joins(await _links(svc, user["tenant_id"], "confirmed"), datasets)
    tables = {d["table_name"] for d in datasets.values()}
    async with svc.app_db.connection() as conn:
        pinned = await (await conn.execute(
            "SELECT id, title, subtitle, chart, sql, view FROM questions WHERE tenant_id = %s AND dataset_id IS NULL "
            "AND pinned_at IS NOT NULL ORDER BY pinned_at", (user["tenant_id"],))).fetchall()
    ordered = layout.apply([{"id": str(q["id"]), "chart": q["chart"], "view": q["view"],
                             "width": "quarter" if q["chart"] == "number" else "half"} for q in pinned],
                           tenant.get("combined_layout"))
    by_id = {str(q["id"]): q for q in pinned}
    pinned = [{**by_id[c["id"]], "_card": c} for c in ordered]
    queries, errors = [], {}
    for q in pinned:
        try:
            sqlguard.check_joins(q["sql"], allowed)
            queries.append(sqlguard.check(q["sql"], schema=tenant["slug"], allowed_tables=tables).sql)
        except sqlguard.UnsafeSQL as e:
            queries.append("")
            errors[str(q["id"])] = ("A link this chart relied on is no longer confirmed."
                                    if "link" in str(e) else str(e))
    to_run = [q for q in queries if q]
    results = iter(await ask.run_many_readonly(ask.reader_conninfo(svc.settings, svc.vault, tenant), to_run)
                   if to_run else [])
    cards = []
    for q, sql_text in zip(pinned, queries, strict=True):
        lay = q["_card"]
        card = {"id": str(q["id"]), "title": lay["title"], "subtitle": q["subtitle"], "pinned": True,
                **{k: lay[k] for k in ("custom_title", "chart", "width", "hidden", "x", "y")}}
        r = next(results) if sql_text else errors.get(str(q["id"]), "Not available")
        if isinstance(r, str):
            card |= {"columns": [], "rows": [], "error": r}
        else:
            card |= {"columns": [{"name": n, "kind": k} for n, k in zip(r.columns, r.types, strict=True)],
                     "rows": r.rows, "error": None}
        cards.append(card)
    await mark_card_failures(svc, user["tenant_id"], cards)
    return {"cards": cards, "needs_rebuild": False}
