"""The AI reads every column and decides what to analyse.

1. pamoq profiles each column exactly (fill rate, distinct values, top values, ranges, samples).
2. The model gets those facts and returns a plan: each column's role, a clear name, its relevance and
   why, plus the charts worth building. Every relevant column is covered; there is no fixed cap.
3. pamoq validates the plan and writes the SQL itself, so dashboards are always safe queries.
   Hard facts override the model (a 99%-empty or constant column is never charted).
If the model is unavailable, the rule-based planner (autodash) is used instead.
"""

import asyncio
import logging
import re
from typing import Literal

from psycopg import sql
from psycopg.rows import dict_row
from pydantic import BaseModel, Field
from pydantic_ai import Agent

from pamoq import autodash
from pamoq.ask import make_model, output_spec
from pamoq.config import Settings
from pamoq.ingest import Column

log = logging.getLogger(__name__)

TOP_VALUES = 8
MAX_CHARTS = 16
MAX_CATEGORIES = 12        # bars per chart; the rest are grouped as "Other"
EMPTY_ENOUGH = 0.9         # ≥ 90% empty → never charted
JUNK = re.compile(r"^#(ref|value|n/a|div/0|name|null)!?", re.IGNORECASE)

Role = Literal["measure", "category", "date", "identifier", "contact", "free_text", "ignore"]


# --- 1. Facts about every column -----------------------------------------------------------------

def orderable(col: sql.Composable, type_: str) -> sql.Composable:
    """MIN/MAX need an ordered type: Postgres has none for booleans (yes/no columns), so compare those as text."""
    return sql.SQL("{}::text").format(col) if type_ == "boolean" else col


async def profile_columns(conn, schema: str, table: str, columns: list[Column]) -> dict:
    t = sql.Identifier(schema, table)
    cur = conn.cursor(row_factory=dict_row)
    await cur.execute(sql.SQL("SELECT COUNT(*) AS n FROM {}").format(t))
    rows = (await cur.fetchone())["n"]
    out = []
    for c in columns:
        col = sql.Identifier(c.name)
        await cur.execute(sql.SQL(
            "SELECT COUNT({c}) AS filled, COUNT(DISTINCT {c}) AS distinct_values, "
            "MIN({o})::text AS min, MAX({o})::text AS max, "
            "AVG(LENGTH({c}::text))::int AS avg_len FROM {t}").format(c=col, o=orderable(col, c.type), t=t))
        p = await cur.fetchone()
        await cur.execute(sql.SQL(
            "SELECT {c}::text AS v, COUNT(*) AS n FROM {t} WHERE {c} IS NOT NULL "
            "GROUP BY 1 ORDER BY 2 DESC LIMIT {k}").format(c=col, t=t, k=sql.Literal(TOP_VALUES)))
        top = [(r["v"][:60], r["n"]) for r in await cur.fetchall()]
        out.append({
            "name": c.name, "header": c.label, "type": c.type, "rows": rows,
            "filled_pct": round(100 * p["filled"] / rows) if rows else 0,
            "distinct": p["distinct_values"], "min": p["min"], "max": p["max"],
            "avg_text_length": p["avg_len"], "top_values": top,
        })
    return {"rows": rows, "columns": out}


# --- 2. The model's plan -----------------------------------------------------------------------------

class ColumnPlan(BaseModel):
    name: str = Field(description="Exact column name from the profile")
    display_name: str = Field(description="Short, clear name for business users, e.g. 'Order date'")
    role: Role
    relevance: Literal["core", "supporting", "ignore"]
    reason: str = Field(description="One short sentence: what this column holds and why it matters or not")


class ChartPlan(BaseModel):
    title: str = Field(description="Specific chart title, e.g. 'Orders by delivery status'")
    chart: Literal["number", "line", "bar", "pie"]
    measure: str | None = Field(default=None, description="Numeric column to aggregate, or null to count rows")
    aggregation: Literal["sum", "avg", "count", "count_distinct"] = "count"
    dimension: str | None = Field(default=None, description="Category or date column to group by, or null for a single number")
    grain: Literal["day", "week", "month"] | None = None


class DatasetPlan(BaseModel):
    summary: str = Field(description=(
        "One sentence explaining what each row represents and the main entities, measures, and time "
        "or status fields this dataset contains. Make it specific enough to distinguish this table "
        "from other tables in the same database."
    ))
    columns: list[ColumnPlan]
    charts: list[ChartPlan]


INSTRUCTIONS = """\
You are a senior business data analyst. You are given a profile of every column in a dataset a small
business uploaded (e.g. sales, orders, deliveries, stock). Decide what is worth analysing.

For EVERY column, return:
- role: measure (amounts/quantities to total or average), category (a grouping with repeated values,
  e.g. status, product, branch, region, agent), date, identifier (order numbers, IDs, codes),
  contact (phone numbers, emails, addresses, names of individual customers), free_text (notes,
  comments, call logs, instructions), or ignore (empty, constant, broken, spreadsheet errors).
- display_name: a clear name; if the header is blank or generic (e.g. "column"), name it from the values.
- relevance: core (central to understanding the business), supporting, or ignore.
- reason: one short sentence.

Rules:
- Phone numbers, IDs and order numbers are NEVER measures, even when they are numeric.
- Columns mostly empty (low filled_pct) or with one repeated value are "ignore".
- Free-text notes and individual customer names/addresses are not categories.
- A column whose values don't match its header (e.g. names under "status") should be described by
  its actual content.

Then propose charts that together cover EVERY core and supporting column (as many as needed, up to 16):
- Start with the key totals (number charts), e.g. total sales, number of orders.
- For each important category: a bar chart (pie only if it has 6 or fewer values).
- For each useful date: a line chart over time with a sensible grain.
- Use aggregation "count" with measure null to count rows (e.g. orders), sum/avg for amounts.
- Titles must be specific and use display names.
- The dataset summary must identify the row-level subject and the useful business concepts in this
  table, so another agent can choose it for a question among several tables.
"""


def build_agent(settings: Settings) -> Agent[None, DatasetPlan]:
    return Agent(make_model(settings), output_type=output_spec(settings, DatasetPlan),
                 instructions=INSTRUCTIONS, retries=2)


def _profile_for_prompt(profile: dict) -> str:
    lines = [f"Dataset: {profile['rows']} rows."]
    for c in profile["columns"]:
        top = "; ".join(f"{v!r}×{n}" for v, n in c["top_values"])
        rng = f" range {c['min']} to {c['max']}" if c["type"] in ("integer", "decimal", "date", "timestamp") else ""
        lines.append(f"- {c['name']} (header {c['header']!r}, {c['type']}, {c['filled_pct']}% filled, "
                     f"{c['distinct']} distinct{rng}, avg length {c['avg_text_length']}): top values {top}")
    return "\n".join(lines)


# --- 3. Validate and turn into safe SQL -------------------------------------------------------------

def _hard_facts(c: dict) -> Role | None:
    """Facts that override the model."""
    if c["filled_pct"] < (1 - EMPTY_ENOUGH) * 100 or c["distinct"] <= 1:
        return "ignore"
    if c["top_values"] and all(JUNK.match(v) or v.lower().startswith("send ") for v, _ in c["top_values"][:2]) \
            and c["distinct"] <= 3:
        return "ignore"
    return None


def _norm(text: str) -> str:
    """Comparable form of a column reference: "Order Number" / "order_no" / "Order #" → "orderno"."""
    t = re.sub(r"number|num\b|#", "no", (text or "").lower())
    return re.sub(r"[^a-z0-9]", "", t)


def resolver(profile: dict):
    """Small models return headers or display names ("Order Number") instead of exact column names
    ("order_no"). Map anything reasonable back to a real column; unknown → None."""
    exact = {c["name"] for c in profile["columns"]}
    keys = {}
    for c in profile["columns"]:
        for k in (c["name"], c["header"]):
            keys.setdefault(_norm(k), c["name"])

    def resolve(ref: str | None) -> str | None:
        if not ref:
            return None
        if ref in exact:
            return ref
        n = _norm(ref)
        if not n:
            return None
        if n in keys:
            return keys[n]
        # "Order Number" → order_no, "Product" → product_name: unique prefix/containment match
        hits = {v for k, v in keys.items() if k and (k.startswith(n) or n.startswith(k))}
        return hits.pop() if len(hits) == 1 else None
    return resolve


def _heuristic_role(c: dict) -> Role:
    """Role for columns the model skipped, from the facts alone."""
    words = _norm(c["header"]) + " " + c["name"]
    if _hard_facts(c):
        return "ignore"
    if re.search(r"phone|tel|mobile|msisdn|whatsapp|email|address|contact|altno", words):
        return "contact"
    if re.search(r"(^|_)(id|no|number|code|ref)$|orderno|invoice", c["name"]):
        return "identifier"
    if c["type"] in ("date", "timestamp"):
        return "date"
    if c["type"] in ("integer", "decimal"):
        return "measure"
    if (c["avg_text_length"] or 0) > 40:
        return "free_text"
    if _good_category(c):
        return "category"
    return "ignore"


def _good_category(c: dict) -> bool:
    """Worth grouping by: repeated values, not free text, not one value per row."""
    return (2 <= c["distinct"] <= max(50, c["rows"] * 0.05)
            and (c["avg_text_length"] or 0) <= 40)


def _q(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


COUNTISH_TITLE = re.compile(r"\b(count|number of|how many|records|rows|entries|distribution|frequency|orders|transactions)\b")
MONEY_TITLE = re.compile(r"\b(sales?|revenue|amounts?|income|turnover|earnings|spend(ing)?|takings)\b")
COUNT_WORDS = re.compile(r"\s*(count|records?|rows?|entries|number of [\w ]+|[\w ]+ count)\s*")


def charts_to_cards(plan: DatasetPlan, profile: dict, schema: str, table: str,
                    _coverage: bool = True, windows: bool = True) -> list[autodash.CardSpec]:
    """`windows`: the database supports window functions (MongoDB doesn't, so no "Other" bucket)."""
    by_name = {c["name"]: c for c in profile["columns"]}
    resolve = resolver(profile)
    roles = column_roles(plan, profile)
    t = f"{_q(schema)}.{_q(table)}"
    usable = {n for n, r in roles.items() if r["relevance"] != "ignore"}
    cards, seen = [], set()

    def titled_measure(title: str) -> str | None:
        """A measure the title promises, e.g. "Total Sales per Branch" → sales_kes."""
        text = f" {re.sub(r'[^a-z0-9]+', ' ', title.lower())} "
        for n, r in roles.items():
            if r["role"] != "measure" or n not in usable:
                continue
            for label in (re.sub(r"\(.*?\)", "", r["display_name"]), n.replace("_", " ")):
                words = re.sub(r"[^a-z0-9]+", " ", label.lower()).strip()
                if words and f" {words} " in text:
                    return n
        return None

    def main_money() -> str | None:
        ms = [n for n, r in roles.items() if r["role"] == "measure" and n in usable
              and by_name[n]["type"] in ("integer", "decimal")]
        return next((n for n in ms if autodash.MONEY_RE.search(n) or autodash.MONEY_RE.search(roles[n]["display_name"].lower())), None)

    def label(n: str | None) -> str | None:
        return (roles.get(n) or {}).get("display_name") or (by_name.get(n) or {}).get("header") or n if n else None

    def value_expr(ch: ChartPlan) -> tuple[str, str, str | None, str] | None:
        """(SQL expression, alias, measure column or None, aggregation)"""
        measure = resolve(ch.measure)
        counting = ch.aggregation == "count" or not ch.measure or bool(COUNT_WORDS.fullmatch(ch.measure.lower()))
        if counting and not COUNTISH_TITLE.search(ch.title.lower()):
            # Small models say "count" for "Total Sales by Branch": the title wins
            promised = measure if measure in usable and roles.get(measure, {}).get("role") == "measure" else None
            promised = promised or titled_measure(ch.title) or (main_money() if MONEY_TITLE.search(ch.title.lower()) else None)
            if promised and by_name[promised]["type"] in ("integer", "decimal"):
                return f"ROUND(SUM({_q(promised)})::numeric, 2)", "value", promised, "sum"
        if ch.aggregation == "count" or not ch.measure or COUNT_WORDS.fullmatch(ch.measure.lower()):
            return "COUNT(*)", "rows", None, "count"   # includes models writing measure: "count"
        if not measure:
            return None                         # a measure that doesn't exist (e.g. "revenue"): skip,
                                                # never count rows under a title that promises money
        if ch.aggregation == "count_distinct":
            return f"COUNT(DISTINCT {_q(measure)})", "count", measure, "count_distinct"
        m = by_name[measure]
        if measure not in usable or m["type"] not in ("integer", "decimal") or roles[measure]["role"] != "measure":
            return None                         # never sum phones, IDs or text
        fn = "AVG" if ch.aggregation == "avg" else "SUM"
        return f"ROUND({fn}({_q(measure)})::numeric, 2)", "value", measure, fn.lower()

    for ch in plan.charts:
        if len(cards) >= MAX_CHARTS:
            break
        v = value_expr(ch)
        if not v:
            continue
        expr, alias, measure_col, agg = v
        facts = {"agg": agg, "measure": label(measure_col), "unit": "rows" if agg == "count" else None}
        if not ch.dimension:
            key = ("number", expr)
            if key in seen:
                continue
            seen.add(key)
            cards.append(autodash.CardSpec(ch.title, "scalar", f"SELECT {expr} AS {alias} FROM {t}", (6, 3),
                                           facts={**facts, "chart": "number"}))
            continue
        dim_name = resolve(ch.dimension)
        d = by_name.get(dim_name) if dim_name else None
        if not d or dim_name not in usable:
            continue
        if d["type"] not in ("date", "timestamp") and (not _good_category(d)
                                                       or roles[dim_name]["role"] in ("date", "measure")):
            continue                            # addresses, names, notes, dates stored as text: not groupings
        dim = _q(dim_name)
        if d["type"] in ("date", "timestamp"):
            grain = ch.grain or "month"
            sql_text = (f"SELECT date_trunc('{grain}', {dim})::date AS {grain}, {expr} AS {alias} FROM {t} "
                        f"WHERE {dim} IS NOT NULL GROUP BY 1 ORDER BY 1")
            spec = autodash.CardSpec(ch.title, "line", sql_text, (24, 6),
                                     {"graph.dimensions": [grain], "graph.metrics": [alias]},
                                     facts={**facts, "chart": "line", "dimension": label(dim_name), "grain": grain})
        else:
            category = f"COALESCE(NULLIF(TRIM({dim}::text), ''), '(empty)')"
            if d["distinct"] <= MAX_CATEGORIES or not windows:
                # Few enough to show them all (or a database without window functions: the top ones)
                sql_text = (f"SELECT {category} AS category, {expr} AS {alias} FROM {t} GROUP BY 1 "
                            f"ORDER BY 2 DESC LIMIT {MAX_CATEGORIES}")
            else:
                # Top categories, the long tail folded into "Other" so the chart stays readable
                sql_text = (
                    f"WITH g AS (SELECT {category} AS category, {expr} AS {alias} "
                    f"FROM {t} GROUP BY 1), r AS (SELECT *, ROW_NUMBER() OVER (ORDER BY {alias} DESC) AS rn FROM g) "
                    f"SELECT CASE WHEN rn <= {MAX_CATEGORIES} THEN category ELSE 'Other' END AS category, "
                    f"SUM({alias}) AS {alias} FROM r GROUP BY 1 ORDER BY MIN(rn) > {MAX_CATEGORIES}, 2 DESC")
            display = "pie" if ch.chart == "pie" and d["distinct"] <= 6 else "row"
            spec = autodash.CardSpec(ch.title, display, sql_text, (12, 6),
                                     {"graph.dimensions": ["category"], "graph.metrics": [alias],
                                      "pie.dimension": "category", "pie.metric": alias},
                                     facts={**facts, "chart": "bar", "dimension": label(dim_name),
                                            "top": MAX_CATEGORIES, "other": windows and d["distinct"] > MAX_CATEGORIES})
        key = (spec.display, sql_text)
        if key in seen:
            continue
        seen.add(key)
        cards.append(spec)
    # Coverage: every important column the plan left out still gets analysed
    if not _coverage:
        return cards
    covered = {resolve(ch.dimension) for ch in plan.charts} | {resolve(ch.measure) for ch in plan.charts}
    measures = [n for n, r in roles.items() if r["role"] == "measure" and n in usable]
    main = next((n for n in measures if autodash.MONEY_RE.search(n)), measures[0] if measures else None)
    extra: list[ChartPlan] = []
    if not any(ch.dimension is None for ch in plan.charts):
        extra.append(ChartPlan(title="Number of records", chart="number", aggregation="count"))
    has_total = {resolve(ch.measure) for ch in plan.charts if ch.dimension is None and ch.aggregation in ("sum", "avg")}
    if main and main not in has_total:  # the main amount always gets a headline total
        name = roles[main]["display_name"]
        extra.append(ChartPlan(title=name if name.lower().startswith("total") else f"Total {name}",
                               chart="number", measure=main, aggregation="sum"))
    for n in measures:
        if n not in covered and n != main:
            extra.append(ChartPlan(title=f"Total {roles[n]['display_name']}", chart="number", measure=n, aggregation="sum"))
    for n, r in roles.items():
        if n in covered or n not in usable:
            continue
        if r["role"] == "date":
            extra.append(ChartPlan(title=f"{roles[main]['display_name'] if main else 'Records'} over time ({r['display_name']})",
                                   chart="line", measure=main, aggregation="sum" if main else "count", dimension=n))
        elif r["role"] == "category":
            extra.append(ChartPlan(title=f"Records by {r['display_name']}", chart="bar", aggregation="count", dimension=n))
            if main:
                extra.append(ChartPlan(title=f"{roles[main]['display_name']} by {r['display_name']}", chart="bar",
                                       measure=main, aggregation="sum", dimension=n))
    if extra:
        cards += charts_to_cards(DatasetPlan(summary="", columns=plan.columns, charts=extra), profile, schema,
                                 table, _coverage=False, windows=windows)[: max(0, MAX_CHARTS - len(cards))]

    # One card per distinct query, then numbers first, trends, breakdowns: reads top-down
    unique = list({(c.display, c.sql): c for c in cards}.values())
    order = {"scalar": 0, "line": 1, "pie": 2, "row": 2}
    return sorted(unique, key=lambda c: order.get(c.display, 3))


NOT_CHARTED = "Mostly empty or a single repeated value, so it isn't charted."


def column_roles(plan: DatasetPlan | None, profile: dict) -> dict[str, dict]:
    """Final reading of every column: the model's answer mapped to real columns, facts filling gaps
    and overriding anything the facts contradict."""
    resolve = resolver(profile)
    planned = {}
    for p in (plan.columns if plan else []):
        name = resolve(p.name) or resolve(p.display_name)
        if name and name not in planned:
            planned[name] = p
    out = {}
    for c in profile["columns"]:
        p = planned.get(c["name"])
        forced = _hard_facts(c)
        heuristic = _heuristic_role(c)
        role = forced or (p.role if p else heuristic)
        # Facts beat the model: identifiers/contacts are never measures, notes never categories
        if role == "measure" and heuristic in ("contact", "identifier"):
            role = heuristic
        if role == "category" and not _good_category(c):
            role = heuristic if heuristic != "category" else "free_text"
        if forced or role == "ignore":
            relevance = "ignore"
        elif p:
            relevance = p.relevance
        else:
            relevance = "supporting" if role in ("measure", "category", "date") else "ignore"
        reason = p.reason if p else "The AI didn't describe this column; its role comes from the values."
        if forced:
            reason = f"{reason} ({NOT_CHARTED})" if p else NOT_CHARTED
        out[c["name"]] = {"role": role, "relevance": relevance, "reason": reason,
                          "display_name": (p.display_name.strip() if p and p.display_name.strip() else c["header"])}
    return out


def analysis_record(plan: DatasetPlan | None, profile: dict, source: str, error: str | None = None) -> dict:
    """What the dataset page shows: each column's role, name, relevance and the reason."""
    roles = column_roles(plan, profile)
    cols = [{"name": c["name"], "header": c["header"], "type": c["type"],
             "filled_pct": c["filled_pct"], "distinct": c["distinct"], **roles[c["name"]]}
            for c in profile["columns"]]
    return {"source": source, "summary": plan.summary if plan else None, "columns": cols,
            "charts": [c.model_dump() for c in plan.charts] if plan else [], "error": error}


async def plan_dataset(settings: Settings, conn, schema: str, table: str, columns: list[Column],
                       profiles: list[autodash.Profile], profile: dict | None = None,
                       windows: bool = True) -> tuple[list[autodash.CardSpec], dict]:
    """AI plan if possible, rules otherwise. Returns dashboard cards and the analysis record.
    `profile`: already computed (live databases profile through their source; `conn` is then None)."""
    if profile is None:
        profile = await profile_columns(conn, schema, table, columns)
    try:
        run = await asyncio.wait_for(build_agent(settings).run(_profile_for_prompt(profile)),
                                     timeout=settings.ai_plan_timeout_s)
        plan = run.output
        cards = charts_to_cards(plan, profile, schema, table, windows=windows)
        if not cards:
            raise ValueError("the plan produced no usable charts")
        # Small models pad the summary with chatter; keep the first sentence
        plan.summary = re.split(r"(?<=[.!?])\s", plan.summary.strip(), maxsplit=1)[0]
        return cards, analysis_record(plan, profile, "ai")
    except Exception as e:  # noqa: BLE001 - never block a dataset on the model
        log.warning("AI planning failed for %s.%s, using rules: %s", schema, table, e)
        empty = DatasetPlan(summary="", columns=[], charts=[])
        cards = charts_to_cards(empty, profile, schema, table, windows=windows) or autodash.plan_cards(schema, table, profiles)
        return cards, analysis_record(None, profile, "rules", f"{e.__class__.__name__}: {e}"[:200])


def rules_plan(profile: dict, schema: str, table: str, profiles: list[autodash.Profile],
               windows: bool = True) -> tuple[list[autodash.CardSpec], dict]:
    """The dashboard from pamoq's own rules, in a moment: shown first, while the AI refines it."""
    empty = DatasetPlan(summary="", columns=[], charts=[])
    cards = charts_to_cards(empty, profile, schema, table, windows=windows) or autodash.plan_cards(schema, table, profiles)
    return cards, analysis_record(None, profile, "rules")


ANALYSE_BY_DEFAULT = {"measure", "category", "date"}


def detect_roles(df) -> dict[str, str]:
    """Quick role per column from the values alone, so the upload review can suggest what to analyse
    without waiting for the AI (which runs when the dashboard is built)."""
    out = {}
    rows = df.height or 1
    for name in df.columns:
        s = df[name]
        filled = rows - s.null_count()
        text = s.cast(str, strict=False).drop_nulls()
        dtype = s.dtype
        typ = ("integer" if dtype.is_integer() else "decimal" if dtype.is_numeric()
               else "date" if str(dtype).startswith(("Date", "Datetime")) else "text")
        top = text.value_counts(sort=True).head(TOP_VALUES).rows() if filled else []
        c = {"name": name, "header": name, "type": typ, "rows": rows,
             "filled_pct": round(100 * filled / rows), "distinct": s.n_unique() - (1 if s.null_count() else 0),
             "avg_text_length": int(text.str.len_chars().mean() or 0) if filled else 0,
             "top_values": [(str(v), n) for v, n in top]}
        out[name] = _heuristic_role(c)
    return out
