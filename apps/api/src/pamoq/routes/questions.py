"""Ask questions about a dataset, see past questions, pin an answer to the dashboard."""

import logging
import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from pamoq import ask, autodash, sqlguard
from pamoq.deps import Services, current_user, load_tenant, services
from pamoq.routes.datasets import _get_owned

log = logging.getLogger(__name__)
router = APIRouter(tags=["questions"])

MB_DISPLAY = {"number": "scalar", "bar": "bar", "line": "line", "pie": "pie", "table": "table"}


class AskBody(BaseModel):
    question: str = Field(min_length=3, max_length=500)


def public(q: dict, rows: list | None = None) -> dict:
    return {
        "id": str(q["id"]), "question": q["question"], "title": q["title"],
        "summary": q["summary"], "explanation": q["explanation"], "sql": q["sql"],
        "chart": q["chart"], "columns": q["columns"], "rows": rows,
        "pinned": q["metabase_card_id"] is not None, "seconds": q["seconds"],
        "created_at": q["created_at"],
    }


@router.post("/datasets/{dataset_id}/ask")
async def ask_question(dataset_id: uuid.UUID, body: AskBody,
                       svc: Annotated[Services, Depends(services)],
                       user: Annotated[dict, Depends(current_user)]) -> dict:
    ds = await _get_owned(svc, user, dataset_id)
    if ds["status"] != "ready":
        raise HTTPException(409, "This data is still being prepared")
    tenant = await load_tenant(svc, user["tenant_id"])
    try:
        out = await ask.ask(svc.settings, svc.vault, tenant, [ds], body.question.strip())
    except ask.AskFailed as e:
        raise HTTPException(422, str(e)) from None
    columns = [{"name": c, "kind": k} for c, k in zip(out.result.columns, out.result.types,
                                                     strict=True)]
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            """INSERT INTO questions (id, tenant_id, user_id, dataset_id, question, title, summary,
                 explanation, sql, chart, columns, attempts, seconds, model)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (uuid.uuid4(), tenant["id"], user["id"], ds["id"], body.question.strip(),
             out.answer.title, out.summary, out.answer.explanation, out.result.sql, out.chart,
             Jsonb(columns), out.attempts, out.seconds, svc.settings.llm_model),
        )
        q = await cur.fetchone()
    log.info("ask ok in %.1fs, %d attempt(s): %s", out.seconds, out.attempts, body.question)
    return public(q, out.result.rows)


@router.get("/datasets/{dataset_id}/questions")
async def list_questions(dataset_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    await _get_owned(svc, user, dataset_id)
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM questions WHERE dataset_id = %s ORDER BY created_at DESC LIMIT 30",
            (dataset_id,))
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
    ds = await _get_owned(svc, user, q["dataset_id"])
    checked = sqlguard.check(q["sql"], schema=tenant["slug"], allowed_tables={ds["table_name"]})
    result = await ask.run_readonly(ask.reader_conninfo(svc.settings, svc.vault, tenant), checked.sql)
    return public(q, result.rows[:ask.UI_ROWS])


@router.post("/questions/{question_id}/pin")
async def pin_question(question_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                       user: Annotated[dict, Depends(current_user)]) -> dict:
    q = await _owned_question(svc, user, question_id)
    if q["metabase_card_id"]:
        return public(q)
    ds = await _get_owned(svc, user, q["dataset_id"])
    tenant = await load_tenant(svc, user["tenant_id"])
    if not ds["metabase_dashboard_id"]:
        raise HTTPException(409, "This dataset has no dashboard yet")

    cols = q["columns"]
    dims = [c["name"] for c in cols if c["kind"] != "number"][:1]
    metrics = [c["name"] for c in cols if c["kind"] == "number"]
    settings = {"graph.dimensions": dims, "graph.metrics": metrics}
    if q["chart"] == "pie" and dims and metrics:
        settings |= {"pie.dimension": dims[0], "pie.metric": metrics[0]}
    card_id = await svc.metabase.create_native_card(
        database_id=tenant["metabase_database_id"], collection_id=tenant["metabase_collection_id"],
        name=q["title"], display=MB_DISPLAY[q["chart"]], sql=q["sql"], settings=settings)
    size = (6, 3) if q["chart"] == "number" else (12, 6)
    await svc.metabase.append_to_dashboard(ds["metabase_dashboard_id"], card_id, size)
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "UPDATE questions SET metabase_card_id = %s WHERE id = %s RETURNING *",
            (card_id, q["id"]))
        return public(await cur.fetchone())


@router.get("/datasets/{dataset_id}/suggestions")
async def suggestions(dataset_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                      user: Annotated[dict, Depends(current_user)]) -> list[str]:
    """Starter questions built from the columns, so nobody faces an empty box."""
    ds = await _get_owned(svc, user, dataset_id)
    cols = ds["columns"]

    def label(c):
        return c["label"].strip().lower()

    def plural(word):
        return word if word.endswith("s") else word + "s"

    nums = [c for c in cols if c["type"] in ("integer", "decimal")
            and not autodash.ID_RE.search(c["name"])]
    measure = next((c for c in nums if autodash.MONEY_RE.search(c["name"])), nums[0] if nums else None)
    cats = [c for c in cols if c["type"] == "text"]
    dates = [c for c in cols if c["type"] in ("date", "timestamp")]
    out = []
    if measure:
        m = re.sub(r"\s*\(.*?\)", "", label(measure))
        out.append(f"What is the total {m}?")
        if cats:
            out.append(f"Which {label(cats[0])} has the highest {m}?")
        if dates:
            out.append(f"How has {m} changed month by month?")
        if len(cats) > 1:
            out.append(f"Top 5 {plural(label(cats[1]))} by {m}")
    elif cats:
        out.append(f"How many rows are there per {label(cats[0])}?")
    if dates and cats:
        out.append(f"Which {label(cats[0])} grew the most over time?")
    return out[:4]
