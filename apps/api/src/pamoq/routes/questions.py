"""Ask questions about a dataset, see past questions, pin an answer to the dashboard."""

import logging
import re
import uuid
from dataclasses import asdict
from typing import Annotated

import sqlglot
from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field
from sqlglot import exp

from pamoq import agents, ask, autodash, commands, explain, model_providers, sources, sqlguard
from pamoq.deps import Services, current_user, load_tenant, services
from pamoq.diagnostics import REFERENCE_HEADER, record
from pamoq.ingest import Column
from pamoq.routes.datasets import _get_owned, dashboard_cards

log = logging.getLogger(__name__)
router = APIRouter(tags=["questions"])


class AskBody(BaseModel):
    question: str = Field(min_length=3, max_length=500)


def public(q: dict, rows: list | None = None) -> dict:
    try:
        parsed = sqlglot.parse_one(q["sql"], read="postgres")
        ctes = {cte.alias_or_name.lower() for cte in parsed.find_all(exp.CTE)}
        used_tables = list(dict.fromkeys(t.name for t in parsed.find_all(exp.Table) if t.name.lower() not in ctes))
    except Exception:  # noqa: BLE001 - tolerate older answers with invalid SQL
        used_tables = []
    return {
        "id": str(q["id"]), "question": q["question"], "title": q["title"], "subtitle": q.get("subtitle"),
        "summary": q["summary"], "explanation": q["explanation"], "sql": q["sql"], "view": q.get("view"),
        "chart": q["chart"], "columns": q["columns"], "rows": rows,
        "pinned": q.get("pinned_at") is not None, "seconds": q["seconds"],
        "checks": q.get("checks") or [], "rounds": q["attempts"],
        "warning": next((c["note"] for c in (q.get("checks") or []) if c.get("status") == "failed"), None),
        "source_dataset_ids": q.get("source_dataset_ids") or ([str(q["dataset_id"])] if q.get("dataset_id") else []),
        "used_tables": used_tables,
        "created_at": q["created_at"],
    }


async def save_answer(svc: Services, tenant: dict, user: dict, dataset_id, question: str, out: agents.Outcome,
                      chart: str | None = None, pin: bool = False, source_dataset_ids: list[str] | None = None) -> dict:
    """Stores a checked answer. `chart`: a chart type the person asked for (fitted to the result);
    `pin`: they asked for it to go on the dashboard."""
    columns = [{"name": c, "kind": k} for c, k in zip(out.result.columns, out.result.types, strict=True)]
    final_chart = ask.fit_chart(chart, out.result) if chart else out.chart
    async with svc.app_db.connection() as conn:
        return await (await conn.execute(
            """INSERT INTO questions (id, tenant_id, user_id, dataset_id, question, title, subtitle, summary,
                 explanation, sql, chart, columns, attempts, seconds, model, checks, pinned_at, source_dataset_ids)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, CASE WHEN %s THEN now() END,%s) RETURNING *""",
            (uuid.uuid4(), tenant["id"], user["id"], dataset_id, question, out.presentation.title,
             out.presentation.subtitle or None, out.presentation.summary, out.draft.intent, out.result.sql,
             final_chart, Jsonb(columns), out.rounds, out.seconds, "analysis",
             Jsonb([asdict(c) for c in out.checks]), pin, Jsonb(source_dataset_ids) if source_dataset_ids else None))).fetchone()


async def run_command(svc: Services, tenant: dict, user: dict, text: str, cards: list[dict],
                      current_layout: dict | None, datasets: list[dict], dataset_id,
                      save_layout, links_text: str = "", allowed_joins: set | None = None,
                      source=None, source_dataset_ids: list[str] | None = None) -> dict:
    """A request to change the dashboard: plan with the model, validate, apply. Returns what changed and
    the previous layout, so the person can undo it in one click."""
    settings = await model_providers.for_tenant(svc, tenant["id"])
    try:
        plan = await commands.plan(settings, cards, text)
    except Exception as e:  # noqa: BLE001
        if model_providers.is_unavailable(e):
            raise model_providers.unavailable(settings) from None
        log.info("dashboard command unavailable: %s", e.__class__.__name__)
        raise HTTPException(503, "pamoq couldn't work out that change right now. Try again, or use Customise on the dashboard.") from None
    new_layout, done = commands.apply_to_layout(current_layout, cards, plan.actions)
    added = []
    for a in [x for x in plan.actions if x.type == "add"]:
        out = None
        for wording in (a.question.strip(), f"What is the {a.question.strip()}?"):   # one retry, as a question
            try:
                out = await agents.answer(settings, svc.vault, tenant, datasets, wording,
                                          links_text=links_text, allowed_joins=allowed_joins, source=source)
                break
            except agents.Failed as e:
                failure = e
        try:
            if out is None:
                raise failure
        except agents.Failed as e:
            log.info("dashboard command add failed after %d checks", len(e.checks))
            done.append(f"Couldn't make a chart for “{a.question}”. Try asking it as a question first.")
            continue
        q = await save_answer(svc, tenant, user, dataset_id, a.question.strip(), out, a.chart, pin=True,
                              source_dataset_ids=source_dataset_ids)
        added.append({**public(q, out.result.rows), "warning": out.warning})
        if a.position == "top":
            new_layout["order"].insert(0, str(q["id"]))
        done.append(f"Added “{q['title']}”")
    if plan.actions:
        await save_layout(new_layout)
    return {"kind": "dashboard", "reply": plan.reply if not done else "Done.", "done": done or [plan.reply],
            "added": added, "previous_layout": current_layout or {"order": [], "cards": {}}}


async def _source(svc: Services, tenant: dict, datasets: list[dict]):
    try:
        return await sources.for_datasets(svc, tenant, datasets)
    except sources.QueryError as e:
        raise HTTPException(409, str(e)) from None


@router.post("/datasets/{dataset_id}/ask")
async def ask_question(dataset_id: uuid.UUID, body: AskBody,
                       svc: Annotated[Services, Depends(services)],
                       request: Request,
                       user: Annotated[dict, Depends(current_user)]) -> dict:
    ds = await _get_owned(svc, user, dataset_id)
    if ds["status"] != "ready":
        raise HTTPException(409, "This data is still being prepared")
    tenant = await load_tenant(svc, user["tenant_id"])
    source = await _source(svc, tenant, [ds])
    text = body.question.strip()
    route = commands.route(text)
    if route.kind == "change":
        async def save_layout(value: dict) -> None:
            async with svc.app_db.connection() as conn:
                await conn.execute("UPDATE datasets SET layout = %s WHERE id = %s", (Jsonb(value), ds["id"]))
        cards = await dashboard_cards(svc, ds)
        return await run_command(svc, tenant, user, text, cards, ds.get("layout"), [ds], ds["id"], save_layout,
                                 source=source, source_dataset_ids=[str(ds["id"])] if source.live else None)
    settings = await model_providers.for_tenant(svc, user["tenant_id"])
    try:
        out = await agents.answer(settings, svc.vault, tenant, [ds], route.question, source=source)
        if out.warning:
            raise agents.Failed(out.warning, out.checks)
    except agents.Failed as e:
        from pamoq.routes import combined
        compatible = await combined._ready_datasets(svc, user["tenant_id"], dataset_id)
        if str(ds["id"]) in compatible and len(compatible) > 1:
            answer = await combined.ask_across(body, svc, user, request, preferred_dataset_id=dataset_id)
            if "kind" not in answer:
                answer["note"] = "This answer used other available tables after the selected dataset could not produce a checked answer."
                source_ids = list(dict.fromkeys([str(ds["id"]), *(answer.get("source_dataset_ids") or [])]))
                async with svc.app_db.connection() as conn:
                    await conn.execute("UPDATE questions SET source_dataset_ids = %s WHERE id = %s AND tenant_id = %s",
                                       (Jsonb(source_ids), uuid.UUID(answer["id"]), tenant["id"]))
                answer["source_dataset_ids"] = source_ids
            return answer
        reference = getattr(request.state, "diagnostic_reference", None)
        attempted_tables = list(dict.fromkeys(re.findall(r"(?:no table called|not) ([a-z][a-z0-9_]*)",
                                                        " ".join(c.note.lower() for c in e.checks))))
        available_tables = [ds["table_name"]]
        reference = await record(svc, user["tenant_id"], "analysis", "error", "answer_checks_failed",
                                 reference=reference,
                                 resource_id=dataset_id, details={"attempted_tables": attempted_tables,
                                                                  "available_tables": available_tables, "checks": [
                                     {"agent": c.agent, "status": c.status, "note": c.note}
                                     for c in e.checks
                                 ]})
        log.info("answer failed after %d checks ref=%s", len(e.checks), reference)
        async with svc.app_db.connection() as conn:
            others = await (await conn.execute(
                "SELECT id, name, columns FROM datasets WHERE tenant_id = %s AND status = 'ready'",
                (tenant["id"],))).fetchall()
        notes = " ".join(c.note.lower() for c in e.checks)
        if ("lacking privileges for underlying table" in notes
                or "cannot read the table used by this query" in str(e).lower()):
            message = ("The connected read-only MySQL account cannot verify or read an underlying table. "
                       "Grant it SELECT on the requested table or view and any required underlying tables, "
                       "then reconnect. If the object is a view, its definition may also require SHOW VIEW.")
        elif attempted_tables:
            message = (f"The query referenced {', '.join(attempted_tables)}, which is not this dataset's table. "
                       f"Available table: {ds['table_name']}.")
        else:
            message = explain.explain(text, ds, list(others))
        raise HTTPException(422, {
            "message": message,
            "checks": [{"agent": c.agent, "status": c.status, "note": c.note} for c in e.checks],
        }, headers={REFERENCE_HEADER: str(reference)}) from None
    pin = route.pin
    q = await save_answer(svc, tenant, user, ds["id"], text, out, route.chart, pin)
    if out.warning:
        await record(svc, user["tenant_id"], "analysis", "warning", "answer_verification_incomplete",
                     resource_id=dataset_id, elapsed_ms=round(out.seconds * 1000))
    note = explain.substitution_note(text, [ds])   # e.g. a city standing in for a country
    return {**public(q, out.result.rows), "warning": out.warning, "note": note, "pinned_now": pin}


@router.get("/datasets/{dataset_id}/questions")
async def list_questions(dataset_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    await _get_owned(svc, user, dataset_id)
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM questions WHERE dataset_id = %s OR (tenant_id = %s AND dataset_id IS NULL AND source_dataset_ids ? %s) ORDER BY created_at DESC LIMIT 30",
            (dataset_id, user["tenant_id"], str(dataset_id)))
        return [public(q) for q in await cur.fetchall()]


async def _owned_question(svc: Services, user: dict, question_id: uuid.UUID) -> dict:
    async with svc.app_db.connection() as conn:
        cur = await conn.execute("SELECT * FROM questions WHERE id = %s AND tenant_id = %s",
                                 (question_id, user["tenant_id"]))
        q = await cur.fetchone()
    if not q:
        raise HTTPException(404, "Question not found")
    return q


@router.get("/questions/{question_id}")
async def rerun_question(question_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> dict:
    """Re-runs saved SQL (no AI involved) so history shows fresh numbers."""
    q = await _owned_question(svc, user, question_id)
    tenant = await load_tenant(svc, user["tenant_id"])
    if q["dataset_id"]:
        ds = await _get_owned(svc, user, q["dataset_id"])
        if ds.get("source") == "live":
            source = await _source(svc, tenant, [ds])
            checked = sqlguard.check(q["sql"], schema=tenant["slug"], allowed_tables=set(source.tables))
            try:
                return public(q, (await source.run(checked.sql)).rows[:ask.UI_ROWS])
            except sources.QueryError as e:
                raise HTTPException(422, f"The database couldn't run this again: {e}") from None
        tables = {ds["table_name"]}
    else:  # a question across datasets
        async with svc.app_db.connection() as conn:
            rows = await (await conn.execute("SELECT table_name FROM datasets WHERE tenant_id = %s",
                                             (tenant["id"],))).fetchall()
        tables = {r["table_name"] for r in rows}
    checked = sqlguard.check(q["sql"], schema=tenant["slug"], allowed_tables=tables)
    result = await ask.run_readonly(ask.reader_conninfo(svc.settings, svc.vault, tenant), checked.sql)
    return public(q, result.rows[:ask.UI_ROWS])


@router.delete("/questions/{question_id}", status_code=204)
async def delete_question(question_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                          user: Annotated[dict, Depends(current_user)]) -> None:
    """Removes one question from history (and from the dashboard, if it was pinned)."""
    q = await _owned_question(svc, user, question_id)
    async with svc.app_db.connection() as conn:
        await conn.execute("DELETE FROM questions WHERE id = %s", (q["id"],))


@router.delete("/datasets/{dataset_id}/questions")
async def clear_questions(dataset_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                          user: Annotated[dict, Depends(current_user)]) -> dict:
    """Clears a dataset's question history. Pinned answers stay on the dashboard."""
    await _get_owned(svc, user, dataset_id)
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "DELETE FROM questions WHERE dataset_id = %s AND tenant_id = %s AND pinned_at IS NULL",
            (dataset_id, user["tenant_id"]))
    return {"cleared": cur.rowcount}


@router.post("/questions/{question_id}/pin")
async def pin_question(question_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                       user: Annotated[dict, Depends(current_user)]) -> dict:
    q = await _owned_question(svc, user, question_id)
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "UPDATE questions SET pinned_at = COALESCE(pinned_at, now()) WHERE id = %s RETURNING *",
            (q["id"],))
        return public(await cur.fetchone())


@router.delete("/questions/{question_id}/pin")
async def unpin_question(question_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> dict:
    q = await _owned_question(svc, user, question_id)
    async with svc.app_db.connection() as conn:
        cur = await conn.execute("UPDATE questions SET pinned_at = NULL WHERE id = %s RETURNING *",
                                 (q["id"],))
        return public(await cur.fetchone())


@router.get("/datasets/{dataset_id}/suggestions")
async def suggestions(dataset_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                      user: Annotated[dict, Depends(current_user)]) -> list[str]:
    """Starter questions from the column profile (same rules as the starter dashboard)."""
    ds = await _get_owned(svc, user, dataset_id)
    if ds["status"] != "ready" or not ds["row_count"]:
        return []
    chosen = set(ds.get("analysis_columns") or [c["name"] for c in ds["columns"]])
    understood = {c["name"]: c for c in (ds.get("analysis") or {}).get("columns", [])}
    cols = [Column(c["name"], understood.get(c["name"], {}).get("display_name") or c["label"], c["type"])
            for c in ds["columns"] if c["name"] in chosen]
    if ds.get("source") == "live":
        tenant = await load_tenant(svc, user["tenant_id"])
        profiles = await (await _source(svc, tenant, [ds])).profile_sql(ds["table_name"], cols)
    else:
        async with svc.warehouse.connection() as conn:
            profiles = await autodash.profile_sql(conn, user["tenant_slug"], ds["table_name"], cols)
    if understood:
        # Only columns the AI considers useful, in the roles it gave them
        keep = {n for n, c in understood.items() if c.get("relevance") != "ignore"}
        profiles = [p for p in profiles if p.name in keep]
    return suggest(profiles)


def suggest(profiles: list[autodash.Profile]) -> list[str]:
    def label(p):
        return re.sub(r"\s*\(.*?\)", "", p.label.strip().lower())

    def plural(word):
        words = word.split()
        if len(words) > 1 and re.fullmatch(r"\w+ed|sold|paid|bought|made|sent|won|lost", words[-1]):
            return " ".join([plural(words[0])] + words[1:])   # "product sold" → "products sold"
        if word.endswith("s"):
            return word
        if re.search(r"(ch|sh|x|z)$", word):
            return word + "es"                                   # branch → branches
        return word[:-1] + "ies" if re.search(r"[^aeiou]y$", word) else word + "s"

    measures = [p for p in profiles if p.is_measure]
    summable = [m for m in measures if m.agg == "SUM"]
    measure = next((m for m in summable if autodash.MONEY_RE.search(m.name)),
                   (summable or measures or [None])[0])
    # Yes/no columns make poor "which X…" questions; prefer real groupings like region or product
    cats = sorted((p for p in profiles if p.is_category), key=lambda p: (p.distinct < 3, p.distinct))
    dates = [p for p in profiles if p.is_date]
    avg_measure = next((m for m in measures if m.agg == "AVG"), None)
    out = []
    if measure:
        m = label(measure)
        word = "total" if measure.agg == "SUM" else "average"
        if m.startswith(("total ", "average ")):      # a column already called "total sales"
            word, m = m.split(" ", 1)
        out.append(f"What is the {word} {m}?")
        if cats:
            out.append(f"Which {label(cats[0])} has the highest {word} {m}?")
        if dates:
            out.append(f"How has {m} changed month by month?")
        if len(cats) > 1:
            out.append(f"Top 5 {plural(label(cats[1]))} by {m}")
    elif cats:
        out.append(f"How many rows are there per {label(cats[0])}?")
    if avg_measure and cats and len(out) < 4:
        out.append(f"Which {label(cats[-1])} has the best average {label(avg_measure)}?")
    return out[:4]
