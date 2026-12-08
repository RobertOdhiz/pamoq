"""Working across datasets: how they link, questions over all of them, side-by-side comparisons, and
a combined dashboard of pinned answers."""

import logging
import re
import uuid
from typing import Annotated, Literal

import sqlglot
from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg import sql
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field
from sqlglot import exp

from pamoq import (
    agents,
    ask,
    commands,
    compare,
    explain,
    layout,
    links,
    model_providers,
    sources,
    sqlguard,
    titles,
)
from pamoq.deps import Services, current_user, load_tenant, services
from pamoq.diagnostics import REFERENCE_HEADER, mark_card_failures, record
from pamoq.routes.questions import public as public_question

log = logging.getLogger(__name__)
router = APIRouter(tags=["combined"])


class MergeSuggestIn(BaseModel):
    dataset_ids: list[uuid.UUID] = Field(min_length=2, max_length=6)


class MergeFieldIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    label: str = Field(min_length=1, max_length=100)
    mappings: dict[str, str | None]
    transforms: dict[str, Literal["identity", "country_code_to_name"]] = Field(default_factory=dict)
    value_maps: dict[str, dict[str, str]] = Field(default_factory=dict)


class MergePreviewIn(BaseModel):
    dataset_ids: list[uuid.UUID] = Field(min_length=2, max_length=6)
    fields: list[MergeFieldIn] = Field(min_length=1, max_length=40)


async def _merge_model_output(svc: Services, tenant_id, output_type, instructions: str, prompt: str):
    from pydantic_ai import Agent

    settings = await model_providers.for_tenant(svc, tenant_id)

    async def run_with(model_settings):
        agent = Agent(ask.make_model(model_settings), output_type=ask.output_spec(model_settings, output_type),
                      instructions=instructions, retries=1)
        return (await agent.run(prompt)).output

    try:
        return await run_with(settings)
    except Exception:
        if getattr(settings, "_linked_model", None) is None:
            raise
        log.info("workspace model rejected merge suggestions; trying platform AI")
        return await run_with(svc.settings)


def _normal_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _merge_sql(datasets: list[dict], fields: list[MergeFieldIn]) -> tuple[str, list[str]]:
    allowed_ids = {str(d["id"]): d for d in datasets}
    if len(allowed_ids) != len(datasets) or len(datasets) < 2:
        raise HTTPException(422, "Choose at least two different datasets.")
    names: set[str] = set()
    selects = []
    coerce_to_text: dict[str, bool] = {}
    warnings = ["This uses UNION ALL, so repeated rows are kept. Review duplicate risk before pinning."]
    for field in fields:
        name = re.sub(r"[^a-zA-Z0-9_]", "_", field.name).strip("_")
        if not name or name in names:
            raise HTTPException(422, "Output column names must be unique and use letters, numbers, or underscores.")
        names.add(name)
        kinds = {column["type"] for d in datasets
                 if (raw := field.mappings.get(str(d["id"]))) is not None
                 for column in d["columns"] if column["name"] == raw}
        coerce_to_text[field.name] = len(kinds) > 1
        if len(kinds) > 1:
            warnings.append(f"{field.label}: source fields have different types ({', '.join(sorted(kinds))}); values are shown as text in the merged table.")
    for ds in datasets:
        known = {c["name"]: c for c in ds["columns"]}
        projections = []
        for field in fields:
            raw = field.mappings.get(str(ds["id"]))
            if raw is None:
                projections.append(f"NULL AS {sql.Identifier(field.name).as_string()}")
                continue
            if raw not in known:
                raise HTTPException(422, f"{raw} is not a column in {ds['name']}.")
            col = sql.Identifier(raw).as_string()
            if field.transforms.get(str(ds["id"])) == "country_code_to_name":
                mapping = {k: v for k, v in field.value_maps.get(str(ds["id"]), {}).items() if v.strip()}
                if len(mapping) > 300 or any(len(k) > 20 or len(v) > 80 for k, v in mapping.items()):
                    raise HTTPException(422, "Country mappings are too large.")
                cases = " ".join(f"WHEN '{k.lower().replace(chr(39), chr(39)*2)}' THEN '{v.replace(chr(39), chr(39)*2)}'" for k, v in mapping.items())
                projections.append(f"CASE lower(trim(CAST({col} AS TEXT))) {cases} ELSE CAST({col} AS TEXT) END AS {sql.Identifier(field.name).as_string()}")
                if mapping:
                    warnings.append(f"{field.label}: values missing from the country mapping stay unchanged.")
            else:
                expr = f"CAST({col} AS TEXT)" if coerce_to_text.get(field.name) else col
                projections.append(f"{expr} AS {sql.Identifier(field.name).as_string()}")
        table = sql.Identifier(ds["table_name"]).as_string()
        selects.append(f"SELECT {', '.join(projections)} FROM {table}")
    return " UNION ALL ".join(selects), list(dict.fromkeys(warnings))


@router.post("/merges/suggest")
async def suggest_merge(body: MergeSuggestIn, svc: Annotated[Services, Depends(services)],
                        user: Annotated[dict, Depends(current_user)]) -> dict:
    ready = await _ready_datasets(svc, user["tenant_id"])
    ids = list(dict.fromkeys(str(i) for i in body.dataset_ids))
    if len(ids) != len(body.dataset_ids) or any(i not in ready for i in ids):
        raise HTTPException(422, "Choose ready datasets from the same available source.")
    selected = [ready[i] for i in ids]
    # Deterministic column alignment is a safe fallback; names and types are evidence, never an auto-merge.
    groups: dict[str, list[dict]] = {}
    for ds in selected:
        for col in ds["columns"]:
            key = _normal_name(col["label"])
            if key:
                groups.setdefault(key, []).append({"dataset_id": str(ds["id"]), "column": col["name"],
                                                    "label": col["label"], "type": col["type"]})
    fields = []
    for key, items in groups.items():
        countryish = "country" in key or "nation" in key
        if len(items) < 2 and not countryish:
            continue
        first = items[0]
        mappings = {str(d["id"]): next((c["name"] for c in d["columns"] if _normal_name(c["label"]) == key), None)
                    for d in selected}
        country_codes = [x for x in items if "code" in _normal_name(x["label"]) or "iso" in _normal_name(x["label"])]
        country_names = [x for x in items if "country" in _normal_name(x["label"]) and x not in country_codes]
        fields.append({"name": re.sub(r"[^a-zA-Z0-9_]", "_", first["column"]), "label": first["label"],
                       "mappings": mappings, "confidence": "strong" if len(items) == len(selected) else "review",
                       "reason": f"Similar column names in {len(items)} of {len(selected)} selected tables.",
                       "country_code_candidates": country_codes, "country_name_candidates": country_names,
                       "types": list(dict.fromkeys(x["type"] for x in items))})
    country_columns = []
    for ds in selected:
        candidates = [c for c in ds["columns"] if "country" in _normal_name(c["label"]) or "nation" in _normal_name(c["label"])]
        candidates.sort(key=lambda c: ("code" in _normal_name(c["label"]) or "iso" in _normal_name(c["label"]), c["label"]))
        if candidates:
            c = candidates[0]
            country_columns.append({"dataset_id": str(ds["id"]), "column": c["name"], "label": c["label"], "type": c["type"]})
    if len(country_columns) >= 2:
        fields = [f for f in fields if "country" not in _normal_name(f["label"]) and "nation" not in _normal_name(f["label"])]
        country_by_dataset = {str(c["dataset_id"]): c["column"] for c in country_columns}
        mappings = {str(d["id"]): country_by_dataset.get(str(d["id"])) for d in selected}
        transforms = {str(c["dataset_id"]): "country_code_to_name" for c in country_columns
                      if "code" in _normal_name(c["label"]) or "iso" in _normal_name(c["label"])}
        fields.append({"name": "country", "label": "Country", "mappings": mappings, "transforms": transforms,
                       "value_maps": {}, "confidence": "review", "reason": "Country columns can be aligned; verify that their values use the same representation.",
                       "country_code_candidates": [c for c in country_columns if str(c["dataset_id"]) in transforms],
                       "country_name_candidates": [c for c in country_columns if str(c["dataset_id"]) not in transforms],
                       "types": list(dict.fromkeys(c["type"] for c in country_columns))})
    # Ask the configured model to identify semantically related table pairs from schema metadata.
    model_note = "Suggestions use column names and types; confirm mappings in the preview."
    try:
        class TablePair(BaseModel):
            left: str
            right: str
            reason: str
        class PairList(BaseModel):
            pairs: list[TablePair]
        payload = [{"id": str(d["id"]), "name": d["name"], "columns": [c["label"] for c in d["columns"]]} for d in selected]
        model_result = await _merge_model_output(
            svc, user["tenant_id"], PairList,
            "Suggest only table pairs that could be safely combined as appended rows (same kind of records). Never infer certainty from names alone.",
            str(payload))
        valid = {str(d["id"]) for d in selected}
        pairs = [{"left": p.left, "right": p.right, "reason": p.reason} for p in model_result.pairs
                 if p.left in valid and p.right in valid and p.left != p.right]
        if pairs:
            model_note = "AI suggestions are based on schema names and need your review."
        else:
            pairs = []
    except Exception as e:  # noqa: BLE001
        log.info("merge suggestions fell back to schema rules: %s", e.__class__.__name__)
        pairs = []
    country_samples = {}
    if country_columns:
        source = await sources.for_datasets(svc, await load_tenant(svc, user["tenant_id"]), selected)
        sample_queries = []
        for item in country_columns:
            ds = next(d for d in selected if str(d["id"]) == item["dataset_id"])
            sample_queries.append(sql.SQL("SELECT DISTINCT {c} AS value FROM {t} WHERE {c} IS NOT NULL LIMIT 40")
                                  .format(c=sql.Identifier(item["column"]), t=sql.Identifier(ds["table_name"])).as_string())
        samples = await source.run_many(sample_queries)
        for item, result in zip(country_columns, samples, strict=True):
            if not isinstance(result, str):
                country_samples[item["dataset_id"]] = [str(row[0]) for row in result.rows if row and row[0] is not None]
    code_dataset_ids = {dataset_id for dataset_id, values in country_samples.items() if values and
                        all(re.fullmatch(r"[A-Za-z]{2,3}", value.strip()) for value in values)}
    for field in fields:
        if "country" in _normal_name(field["label"]):
            transforms = dict(field.get("transforms", {}))
            for dataset_id in code_dataset_ids:
                transforms[dataset_id] = "country_code_to_name"
            field["transforms"] = transforms
            if code_dataset_ids:
                field["reason"] += " Country-code suggestions need your review."
            else:
                field["reason"] += " Values such as numeric country IDs are kept as provided."
    country_suggestions = {}
    if country_samples:
        try:
            class CountryMapProposal(BaseModel):
                mappings: dict[str, dict[str, str]]
            country_map = await _merge_model_output(
                svc, user["tenant_id"], CountryMapProposal,
                "Map only recognized ISO country codes in the supplied sample to their common English country names. Do not guess unknown values. Return only codes actually present, preserving each dataset ID.",
                str(country_samples))
            proposed = country_map.mappings
            for dataset_id, mapping in proposed.items():
                observed = {v.lower() for v in country_samples.get(dataset_id, [])}
                country_suggestions[dataset_id] = {k.lower(): v for k, v in mapping.items()
                                                   if k.lower() in observed and re.fullmatch(r"[A-Za-z]{2,3}", k)
                                                   and len(v) <= 80}
            for field in fields:
                if "country" in _normal_name(field["label"]):
                    field["value_maps"] = country_suggestions
                    if country_suggestions:
                        field["reason"] += " pamoq proposed names for recognized country codes; review them."
        except Exception as e:  # noqa: BLE001
            log.info("country mapping suggestions unavailable: %s", e.__class__.__name__)
    type_conflicts = [f"{f['label']}: mixed source types ({', '.join(f['types'])})." for f in fields if len(f.get("types", [])) > 1]
    return {"datasets": [{"id": str(d["id"]), "name": d["name"], "columns": d["columns"]} for d in selected],
            "fields": fields, "table_pairs": pairs, "note": model_note,
            "country_samples": country_samples,
            "country_suggestions": country_suggestions,
            "conflicts": ["Appending tables can preserve duplicate records.", *type_conflicts]}


@router.post("/merges/preview")
async def preview_merge(body: MergePreviewIn, svc: Annotated[Services, Depends(services)],
                        user: Annotated[dict, Depends(current_user)]) -> dict:
    ready = await _ready_datasets(svc, user["tenant_id"])
    ids = list(dict.fromkeys(str(i) for i in body.dataset_ids))
    if len(ids) != len(body.dataset_ids) or any(i not in ready for i in ids):
        raise HTTPException(422, "Choose ready datasets from the same available source.")
    selected = [ready[i] for i in ids]
    tenant = await load_tenant(svc, user["tenant_id"])
    query, warnings = _merge_sql(selected, body.fields)
    allowed = {d["table_name"] for d in selected}
    checked = sqlguard.check(query, schema=tenant["slug"], allowed_tables=allowed)
    source = await sources.for_datasets(svc, tenant, selected)
    source.check(checked.sql)
    # The preview is bounded and never writes to a source.
    preview_sql = f"SELECT * FROM ({checked.sql}) AS merged_preview LIMIT 50"
    result = await source.run(preview_sql)
    if isinstance(result, str):
        raise HTTPException(422, result)
    return {"columns": [{"name": n, "kind": k} for n, k in zip(result.columns, result.types, strict=True)],
            "rows": result.rows, "warnings": warnings, "row_count": len(result.rows), "sql": checked.original}


@router.post("/merges/save")
async def save_merge(body: MergePreviewIn, svc: Annotated[Services, Depends(services)],
                     user: Annotated[dict, Depends(current_user)]) -> dict:
    preview = await preview_merge(body, svc, user)
    ready = await _ready_datasets(svc, user["tenant_id"])
    selected = [ready[str(i)] for i in body.dataset_ids]
    tenant = await load_tenant(svc, user["tenant_id"])
    user_row = user
    cols = preview["columns"]
    async with svc.app_db.connection() as conn:
        q = await (await conn.execute(
            """INSERT INTO questions (id,tenant_id,user_id,dataset_id,question,title,subtitle,summary,explanation,sql,chart,
               columns,attempts,seconds,model,checks,pinned_at,source_dataset_ids)
               VALUES (%s,%s,%s,NULL,%s,%s,%s,%s,%s,%s,'table',%s,1,0,'merge',%s,now(),%s) RETURNING *""",
            (uuid.uuid4(), tenant["id"], user_row["id"], "Merged table: " + ", ".join(d["name"] for d in selected),
             "Merged data", "Read-only union of selected tables", f"Previewed {preview['row_count']} rows.",
             "Rows are appended with UNION ALL; duplicate rows are preserved.", preview["sql"], Jsonb(cols),
             Jsonb([{"agent": "Merge preview", "status": "passed", "note": w} for w in preview["warnings"]]),
             Jsonb([str(d["id"]) for d in selected])))).fetchone()
    return {**public_question(q, preview["rows"]), "pinned_now": True, "warnings": preview["warnings"]}


async def _ready_datasets(svc: Services, tenant_id, preferred_dataset_id=None) -> dict[str, dict]:
    async with svc.app_db.connection() as conn:
        rows = await (await conn.execute(
            "SELECT * FROM datasets WHERE tenant_id = %s AND status = 'ready' ORDER BY created_at",
            (tenant_id,))).fetchall()
    warehouse = [d for d in rows if d.get("source") != "live"]
    live = [d for d in rows if d.get("source") == "live"]
    if preferred_dataset_id is not None:
        preferred = next((d for d in rows if str(d["id"]) == str(preferred_dataset_id)), None)
        if preferred is None:
            return {}
        if preferred.get("source") == "live":
            return {str(d["id"]): d for d in live if d.get("connection_id") == preferred.get("connection_id")}
        return {str(d["id"]): d for d in warehouse}
    # A single live database can be queried as a group. Never mix remote sources or warehouse data.
    if live and len({str(d.get("connection_id")) for d in live}) == 1 and not warehouse:
        return {str(d["id"]): d for d in live}
    return {str(d["id"]): d for d in warehouse}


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
        found = await links.detect(settings, app, wh, tenant, svc)
    return {"found": found}


async def detect_quietly(svc: Services, tenant_id) -> None:
    """After a dataset is ready: look for links in the background; never fails the import."""
    try:
        async with svc.app_db.connection() as conn:
            live = await (await conn.execute("SELECT 1 FROM datasets WHERE tenant_id = %s AND status = 'ready' AND source = 'live' LIMIT 1",
                                             (tenant_id,))).fetchone()
        if live:
            return  # Live link scans are explicit; avoid repeatedly querying a customer's database in background.
        tenant = await load_tenant(svc, tenant_id)
        settings = await model_providers.for_tenant(svc, tenant_id)
        async with svc.app_db.connection() as app, svc.warehouse.connection() as wh:
            await links.detect(settings, app, wh, tenant, svc)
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
                model: str, checks: list, subtitle: str | None = None,
                source_dataset_ids: list[str] | None = None) -> dict:
    async with svc.app_db.connection() as conn:
        return await (await conn.execute(
            """INSERT INTO questions (id, tenant_id, user_id, dataset_id, question, title, subtitle, summary,
                 explanation, sql, chart, columns, attempts, seconds, model, checks, source_dataset_ids)
               VALUES (%s,%s,%s,NULL,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (uuid.uuid4(), tenant["id"], user["id"], question, title, subtitle, summary, explanation, sql,
             chart, Jsonb(columns), rounds, seconds, model, Jsonb(checks),
             Jsonb(source_dataset_ids) if source_dataset_ids else None))).fetchone()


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
                     user: Annotated[dict, Depends(current_user)], request: Request,
                     preferred_dataset_id: uuid.UUID | None = None) -> dict:
    from pamoq.routes.questions import (  # local import: questions imports datasets
        run_command,
        save_answer,
    )

    datasets = await _ready_datasets(svc, user["tenant_id"], preferred_dataset_id)
    if not datasets:
        raise HTTPException(409, "Add some data first.")
    tenant = await load_tenant(svc, user["tenant_id"])
    confirmed = await _links(svc, user["tenant_id"], "confirmed")
    source = await sources.for_datasets(svc, tenant, list(datasets.values()))
    compatible_links = [k for k in confirmed if str(k["left_dataset"]) in datasets and str(k["right_dataset"]) in datasets]
    links_text = links.describe_for_ai(compatible_links, datasets)
    joins = _allowed_joins(confirmed, datasets)
    text = body.question.strip()
    route = commands.route(text)
    if route.kind == "change":
        async def save_layout(value: dict) -> None:
            async with svc.app_db.connection() as conn:
                await conn.execute("UPDATE tenants SET combined_layout = %s WHERE id = %s", (Jsonb(value), tenant["id"]))
        return await run_command(svc, tenant, user, text, await combined_cards(svc, tenant),
                                 tenant.get("combined_layout"), list(datasets.values()), None, save_layout,
                                 links_text, joins, source=source,
                                 source_dataset_ids=[str(d["id"]) for d in datasets.values()] if source.live else None)
    settings = await model_providers.for_tenant(svc, user["tenant_id"])
    attempted_scopes = [[d["table_name"] for d in datasets.values()]]
    failure = None
    try:
        out = await agents.answer(settings, svc.vault, tenant, list(datasets.values()), route.question,
                                  links_text=links_text, allowed_joins=joins, source=source, compact_schema=True)
    except agents.Failed as first_failure:
        failure = first_failure
        # A large workspace can exceed a provider's input limit. Try every table in a smaller
        # checked scope before concluding that the available data cannot answer the question.
        words = set(re.findall(r"[a-z0-9]+", text.lower()))
        ranked = sorted(datasets.values(), key=lambda d: -len(words & set(re.findall(
            r"[a-z0-9]+", " ".join([d["name"]] + [c["label"] for c in d["columns"]]).lower()))))
        out = None
        for candidate in ranked:
            attempted_scopes.append([candidate["table_name"]])
            try:
                out = await agents.answer(settings, svc.vault, tenant, [candidate], route.question,
                                          source=source, compact_schema=True)
                break
            except agents.Failed as scoped_failure:
                failure = scoped_failure
        if out is None:
            for link in compatible_links:
                pair = [datasets[str(i)] for i in (link["left_dataset"], link["right_dataset"])]
                if len({str(d["id"]) for d in pair}) != 2:
                    continue
                attempted_scopes.append([d["table_name"] for d in pair])
                try:
                    out = await agents.answer(settings, svc.vault, tenant, pair, route.question,
                                              links_text=links.describe_for_ai([link], datasets),
                                              allowed_joins=_allowed_joins([link], datasets), source=source,
                                              compact_schema=True)
                    break
                except agents.Failed as scoped_failure:
                    failure = scoped_failure
    if out is None:
        assert failure is not None
        checks = [{"agent": c.agent, "status": c.status, "note": c.note} for c in failure.checks]
        attempted = list(dict.fromkeys(re.findall(r"(?:no table called|not) ([a-z][a-z0-9_]*)", " ".join(c.note.lower() for c in failure.checks))))
        available = [d["table_name"] for d in datasets.values()]
        message = explain.explain(text, None, list(datasets.values()))
        if attempted:
            message = f"The query referenced {', '.join(attempted)}, which is not available here. Available tables: {', '.join(available)}."
        elif any("too large" in c.note.lower() for c in failure.checks):
            message = f"The model could not accept the table schema for this question. Available tables: {', '.join(available)}."
        else:
            message = f"{message} Available tables: {', '.join(available)}."
        reference = await record(svc, user["tenant_id"], "analysis", "error", "answer_checks_failed",
                                 reference=getattr(request.state, "diagnostic_reference", None),
                                 details={"checks": checks, "attempted_tables": attempted, "available_tables": available,
                                          "attempted_scopes": attempted_scopes})
        raise HTTPException(422, {"message": message, "checks": checks,
                                  "attempted_tables": attempted, "available_tables": available},
                            headers={REFERENCE_HEADER: str(reference)}) from None
    pin = route.pin
    try:
        used_tables = {table.name.lower() for table in sqlglot.parse_one(out.result.sql, read="postgres").find_all(exp.Table)}
    except Exception:  # noqa: BLE001 - invalid stored SQL should not hide a checked answer
        used_tables = set()
    used_ids = [str(d["id"]) for d in datasets.values() if d["table_name"].lower() in used_tables]
    q = await save_answer(svc, tenant, user, None, text, out, route.chart, pin,
                          used_ids or [str(d["id"]) for d in datasets.values()])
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
    try:
        source = await sources.for_datasets(svc, tenant, list(datasets.values()))
        source.check(checked.sql)
        result = await source.run(checked.sql) if source.live else await ask.run_readonly(
            ask.reader_conninfo(svc.settings, svc.vault, tenant), checked.sql)
    except sources.QueryError as e:
        raise HTTPException(409, str(e)) from None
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
                    "compare", checks, subtitle,
                    [str(it.dataset_id) for it in body.items] if source.live else None)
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
            "SELECT id, title, subtitle, chart, sql, view, source_dataset_ids FROM questions WHERE tenant_id = %s AND dataset_id IS NULL "
            "AND pinned_at IS NOT NULL ORDER BY pinned_at", (user["tenant_id"],))).fetchall()
    ordered = layout.apply([{"id": str(q["id"]), "chart": q["chart"], "view": q["view"],
                             "width": "quarter" if q["chart"] == "number" else "half"} for q in pinned],
                           tenant.get("combined_layout"))
    by_id = {str(q["id"]): q for q in pinned}
    pinned = [{**by_id[c["id"]], "_card": c} for c in ordered]
    queries, errors, source_by_card = [], {}, {}
    for q in pinned:
        try:
            source_ids = [str(i) for i in (q.get("source_dataset_ids") or [])]
            if source_ids:
                selected = [datasets[i] for i in source_ids if i in datasets]
                if len(selected) != len(source_ids):
                    raise sqlguard.UnsafeSQL("A source table for this card is no longer available.")
                checked = sqlguard.check(q["sql"], schema=tenant["slug"], allowed_tables={d["table_name"] for d in selected})
                source_by_card[str(q["id"])] = await sources.for_datasets(svc, tenant, selected)
                source_by_card[str(q["id"])].check(checked.sql)
                queries.append(checked.sql)
            else:
                sqlguard.check_joins(q["sql"], allowed)
                queries.append(sqlguard.check(q["sql"], schema=tenant["slug"], allowed_tables=tables).sql)
        except sqlguard.UnsafeSQL as e:
            queries.append("")
            errors[str(q["id"])] = ("A link this chart relied on is no longer confirmed."
                                    if "link" in str(e) else str(e))
    to_run = [query for query, card in zip(queries, pinned, strict=True)
              if query and str(card["id"]) not in source_by_card]
    result_by_card = {}
    if to_run:
        warehouse_results = iter(await ask.run_many_readonly(ask.reader_conninfo(svc.settings, svc.vault, tenant), to_run))
        for card, query in zip(pinned, queries, strict=True):
            if query and str(card["id"]) not in source_by_card:
                result_by_card[str(card["id"])] = next(warehouse_results)
    for card, query in zip(pinned, queries, strict=True):
        card_id = str(card["id"])
        if query and card_id in source_by_card:
            result_by_card[card_id] = await source_by_card[card_id].run(query)
    cards = []
    for q, sql_text in zip(pinned, queries, strict=True):
        lay = q["_card"]
        card = {"id": str(q["id"]), "title": lay["title"], "subtitle": q["subtitle"], "pinned": True,
                **{k: lay[k] for k in ("custom_title", "chart", "width", "hidden", "x", "y")}}
        r = result_by_card.get(str(q["id"])) if sql_text else errors.get(str(q["id"]), "Not available")
        if isinstance(r, str):
            card |= {"columns": [], "rows": [], "error": r}
        else:
            card |= {"columns": [{"name": n, "kind": k} for n, k in zip(r.columns, r.types, strict=True)],
                     "rows": r.rows, "error": None}
        cards.append(card)
    await mark_card_failures(svc, user["tenant_id"], cards)
    return {"cards": cards, "needs_rebuild": False}
