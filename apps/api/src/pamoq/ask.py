"""Ask a question in plain language → SQL → validated → run as the tenant's read-only role → answer.

The model only sees table structure plus a few sample values per column. Result rows are sent to it
only to write the one-sentence answer, and that can be switched off (LLM_SEES_RESULTS=false).
"""

import datetime as dt
import decimal
import logging
import time
from dataclasses import dataclass, field
from typing import Literal

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from pydantic import BaseModel, Field
from pydantic_ai import Agent, ModelRetry, NativeOutput, PromptedOutput, RunContext, ToolOutput
from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from pamoq import model_providers, sqlguard, tenants
from pamoq.config import Settings
from pamoq.security import Vault

log = logging.getLogger(__name__)

ChartType = Literal["number", "bar", "line", "pie", "table"]
UI_ROWS = 500
SAMPLE_VALUES = 12


class SQLAnswer(BaseModel):
    sql: str = Field(description="One PostgreSQL SELECT query that answers the question")
    chart: ChartType = Field(description=(
        "number: a single value. bar: compare categories. line: change over time. "
        "pie: share of a whole with few categories. table: a list of records."))
    title: str = Field(description="Short title for the result, e.g. 'Revenue by region'")
    explanation: str = Field(description="One plain-language sentence on how the answer was "
                                         "calculated, for someone who doesn't know SQL")


@dataclass
class Result:
    columns: list[str] = field(default_factory=list)
    types: list[str] = field(default_factory=list)   # number | date | text
    rows: list[list] = field(default_factory=list)
    sql: str = ""
    ms: int = 0


@dataclass
class AskDeps:
    question: str
    conninfo: str
    schema: str
    tables: set[str]
    tables_prompt: str = ""
    result: Result | None = None
    attempts: list[str] = field(default_factory=list)


INSTRUCTIONS = """\
You turn business questions into a single PostgreSQL SELECT query.

Rules:
- Use only the tables and columns listed below. Column names are exact; quote nothing unless needed.
- Give result columns short readable aliases (e.g. total_revenue, month, region).
- For "over time" questions group by date_trunc with the grain shown next to the date column
  (day, week, month or year) and order by the date.
- For "top"/"highest" questions, order descending and LIMIT to a sensible number (default 10),
  and leave out rows where the grouping column is NULL or empty (e.g. WHERE brand IS NOT NULL).
- Round decimals with ROUND(x::numeric, 2).
- Do NOT add filters the question doesn't ask for. "Revenue" means all rows unless the user says
  otherwise (e.g. don't exclude returns, cancellations or nulls on your own).
- For "which X has the highest/lowest" questions, return the X and the value it was ranked by.
- "Highest/most/top X by amount" means the TOTAL per X (SUM ... GROUP BY X), not the single largest
  row (MAX), unless the question says "single", "largest order", "biggest sale" or similar.
- If the question can't be answered from these columns, write the closest useful query and say so
  in the explanation.
- Columns are annotated [role: name. reason]. Never sum identifier or contact columns (phone
  numbers, order numbers); group by category columns; prefer columns whose role fits the question.
  Every column is available, including ones marked ignore, if the question asks for them.

- When several tables are listed, say which dataset each number comes from (e.g. a "dataset"
  column), and follow the rules about links below the tables exactly.

{tables}

Reminder: only filter rows when the question explicitly asks for it (e.g. "excluding returns",
"in the North"). Totals, rankings and trends use ALL rows by default.
"""


def json_value(v):
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (dt.date, dt.datetime, dt.time)):
        return v.isoformat()
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)


def kind_of(type_code: int) -> str:
    # Postgres OIDs: int2/4/8, float4/8, numeric | date, timestamp(tz)
    if type_code in (20, 21, 23, 700, 701, 1700):
        return "number"
    if type_code in (1082, 1114, 1184):
        return "date"
    return "text"


def reader_conninfo(settings: Settings, vault: Vault, tenant: dict, timeout_ms: int = 15000) -> str:
    info = conninfo_to_dict(settings.warehouse_database_url)
    info.update(user=tenants.reader_role(tenant["slug"]),
                password=vault.decrypt(tenant["ro_password_enc"]),
                options=f"-c statement_timeout={timeout_ms}")
    return make_conninfo(**info)


async def run_readonly(conninfo: str, query: str) -> Result:
    """Runs a checked SELECT as the tenant's read-only role inside a READ ONLY transaction that is
    always rolled back: nothing is ever committed, whatever the query."""
    started = time.perf_counter()
    async with await psycopg.AsyncConnection.connect(conninfo, connect_timeout=5) as conn:
        await conn.set_read_only(True)
        async with conn.transaction(force_rollback=True):
            cur = await conn.execute(query)
            rows = await cur.fetchall()
            desc = cur.description or []
    return Result(columns=[d.name for d in desc], types=[kind_of(d.type_code) for d in desc],
                  rows=[[json_value(v) for v in r] for r in rows], sql=query,
                  ms=int((time.perf_counter() - started) * 1000))


async def run_many_readonly(conninfo: str, queries: list[str]) -> list[Result | str]:
    """Runs several checked SELECTs on one read-only connection (one dashboard load). Each query
    gets its own savepoint so one failure doesn't sink the rest; the whole transaction is always
    rolled back. Returns a Result, or a short error message, per query."""
    out: list[Result | str] = []
    async with await psycopg.AsyncConnection.connect(conninfo, connect_timeout=5) as conn:
        await conn.set_read_only(True)
        async with conn.transaction(force_rollback=True):
            for q in queries:
                started = time.perf_counter()
                try:
                    async with conn.transaction():
                        cur = await conn.execute(q)
                        rows = await cur.fetchall()
                        desc = cur.description or []
                except psycopg.Error as e:
                    out.append((e.diag.message_primary if e.diag else None) or e.__class__.__name__)
                    continue
                out.append(Result(columns=[d.name for d in desc],
                                  types=[kind_of(d.type_code) for d in desc],
                                  rows=[[json_value(v) for v in r] for r in rows[:UI_ROWS]], sql=q,
                                  ms=int((time.perf_counter() - started) * 1000)))
    return out


async def dry_run(conninfo: str, query: str) -> None:
    """Checks a query against the real tables without running it: EXPLAIN plans the query (catching
    syntax errors, unknown columns, type mistakes) but never executes it. Always rolled back."""
    async with await psycopg.AsyncConnection.connect(conninfo, connect_timeout=5) as conn:
        await conn.set_read_only(True)
        async with conn.transaction(force_rollback=True):
            await conn.execute(f"EXPLAIN {query}")


async def describe_tables(conninfo: str, schema: str, datasets: list[dict]) -> str:
    """Table structure plus sample values, so the model uses real category values in filters."""
    parts = []
    async with await psycopg.AsyncConnection.connect(conninfo, connect_timeout=5) as conn:
        for ds in datasets:
            analysis = ds.get("analysis") or {}
            understood = {a["name"]: a for a in analysis.get("columns", [])}
            lines = [f'Table {ds["table_name"]}  -- "{ds["name"]}", {ds["row_count"] or 0} rows']
            if analysis.get("summary"):
                lines.append(f"  -- About this data: {analysis['summary']}")
            t = sql.Identifier(schema, ds["table_name"])
            chosen = set(ds.get("analysis_columns") or [c["name"] for c in ds["columns"]])
            for col in [c for c in ds["columns"] if c["name"] in chosen]:
                c = sql.Identifier(col["name"])
                hint = ""
                try:
                    if col["type"] in ("text", "boolean"):
                        cur = await conn.execute(sql.SQL(
                            "SELECT {c}::text, COUNT(*) FROM {t} WHERE {c} IS NOT NULL "
                            "GROUP BY 1 ORDER BY 2 DESC LIMIT {n}").format(
                                c=c, t=t, n=sql.Literal(SAMPLE_VALUES + 1)))
                        vals = [r[0] for r in await cur.fetchall()]
                        more = ", ..." if len(vals) > SAMPLE_VALUES else ""
                        hint = "values: " + ", ".join(repr(v[:40]) for v in vals[:SAMPLE_VALUES]) + more
                    elif col["type"] in ("integer", "decimal", "date", "timestamp"):
                        cur = await conn.execute(sql.SQL("SELECT MIN({c}), MAX({c}) FROM {t}")
                                                 .format(c=c, t=t))
                        lo, hi = await cur.fetchone()
                        hint = f"range: {json_value(lo)} to {json_value(hi)}"
                        if col["type"] in ("date", "timestamp"):
                            hint += grain_hint(lo, hi)
                except psycopg.Error:
                    pass
                label = f'  -- "{col["label"]}"' if col["label"] != col["name"] else ""
                a = understood.get(col["name"])
                meaning = ""
                if a and a.get("role"):
                    # The planner's reading: real meaning, and which columns aren't worth using
                    meaning = f'  [{a["role"]}: {a.get("display_name") or ""}. {a.get("reason") or ""}]'
                lines.append(f"  {col['name']} {col['type']}{label}  {hint}{meaning}".rstrip())
            parts.append("\n".join(lines))
    return "\n\n".join(parts)


def grain_hint(lo, hi) -> str:
    """Which date_trunc grain gives a readable trend for this date range: months over a 3-week span
    would collapse everything into one point."""
    if not lo or not hi:
        return ""
    days = (hi - lo).days if hasattr(hi - lo, "days") else 0
    grain = "day" if days <= 45 else "week" if days <= 180 else "month" if days <= 365 * 3 else "year"
    return f" (over time: group by date_trunc('{grain}', …))"


def make_model(settings: Settings) -> Model:
    if settings._linked_model is not None:
        return settings._linked_model.build()
    if settings.llm_provider == "hosted":
        return model_providers.platform_model(settings)
    if settings.llm_provider == "groq" and not settings.llm_api_key.get_secret_value():
        raise model_providers.unavailable(settings)
    return OpenAIChatModel(settings.llm_model, provider=OpenAIProvider(
        base_url=settings.llm_base_url, api_key=settings.llm_api_key.get_secret_value()))


def output_spec(settings: Settings, cls):
    return {"native": NativeOutput, "prompted": PromptedOutput, "tool": ToolOutput}[
        settings.llm_output_mode](cls)


def build_sql_agent(settings: Settings) -> Agent[AskDeps, SQLAnswer]:
    agent = Agent(make_model(settings), output_type=output_spec(settings, SQLAnswer),
                  deps_type=AskDeps, retries=3)

    @agent.instructions
    def tables(ctx: RunContext[AskDeps]) -> str:
        return ctx.deps.tables_prompt

    @agent.output_validator
    async def validate_and_run(ctx: RunContext[AskDeps], out: SQLAnswer) -> SQLAnswer:
        ctx.deps.attempts.append(out.sql)
        try:
            checked = sqlguard.check(out.sql, schema=ctx.deps.schema, allowed_tables=ctx.deps.tables)
        except sqlguard.UnsafeSQL as e:
            raise ModelRetry(f"{e} Rewrite the query.") from None
        extra = sqlguard.unrequested_filters(out.sql, ctx.deps.question)
        if extra and len(ctx.deps.attempts) <= 2:  # don't loop forever if the model insists
            raise ModelRetry(f"The question doesn't ask to filter on {', '.join(extra)}. "
                             "Remove that condition and use all rows.")
        try:
            ctx.deps.result = await run_readonly(ctx.deps.conninfo, checked.sql)
        except psycopg.errors.QueryCanceled:
            raise ModelRetry("The query took too long. Write a simpler, more aggregated query.") from None
        except psycopg.Error as e:
            msg = (e.diag.message_primary if e.diag else None) or str(e).splitlines()[0]
            raise ModelRetry(f"PostgreSQL error: {msg}. Fix the query.") from None
        ctx.deps.result.sql = checked.original
        return out

    return agent


def build_summary_agent(settings: Settings) -> Agent[None, str]:
    return Agent(make_model(settings), output_type=str, retries=1, instructions=(
        "You state the answer to a business question in ONE short, plain sentence for a "
        "non-technical reader, using the query result. Mention the key number(s), formatted "
        "with thousands separators. No SQL, no preamble, no markdown."))


def fit_chart(chart: ChartType, r: Result) -> ChartType:
    """Correct the model's chart choice to what the result can actually show."""
    numeric = [i for i, t in enumerate(r.types) if t == "number"]
    if len(r.rows) == 1 and len(r.columns) == 1:
        return "number"
    if not numeric or len(r.columns) < 2:
        return "table"
    if len(r.rows) == 1 and len(numeric) == 1 and len(r.columns) == 2:
        return "number"  # e.g. "which region is highest" → West, 120,424
    if chart == "number":
        return "number" if len(r.rows) == 1 and len(numeric) == len(r.columns) else "bar"
    if chart == "line" and "date" not in r.types:
        return "bar"
    if chart == "pie" and (len(r.rows) > 8 or len(numeric) != 1):
        return "bar"
    return chart


@dataclass
class AskOutcome:
    answer: SQLAnswer
    result: Result
    chart: ChartType
    summary: str
    attempts: int
    seconds: float


class AskFailed(Exception):
    pass


async def ask(settings: Settings, vault: Vault, tenant: dict, datasets: list[dict],
              question: str) -> AskOutcome:
    started = time.perf_counter()
    conninfo = reader_conninfo(settings, vault, tenant)
    deps = AskDeps(question=question, conninfo=conninfo, schema=tenant["slug"],
                   tables={d["table_name"] for d in datasets},
                   tables_prompt=INSTRUCTIONS.format(
                       tables=await describe_tables(conninfo, tenant["slug"], datasets)))
    try:
        run = await build_sql_agent(settings).run(question, deps=deps)
    except Exception as e:
        log.warning("ask failed after %d attempts: %s | %s", len(deps.attempts), e, deps.attempts)
        raise AskFailed("I couldn't work out a query for that question. Try rephrasing it, or "
                        "mention the column you're interested in.") from e
    answer, result = run.output, deps.result
    chart = fit_chart(answer.chart, result)

    summary = answer.explanation
    if settings.llm_sees_results:
        if not result.rows:
            summary = "There is no data matching that question."
        else:
            preview = [result.columns] + result.rows[:20]
            try:
                s = await build_summary_agent(settings).run(
                    f"Question: {question}\nResult (first rows, header first): {preview}")
                summary = s.output.strip().strip('"')
            except Exception as e:  # noqa: BLE001 - the chart is still useful without a sentence
                log.warning("summary failed: %s", e)
    result.rows = result.rows[:UI_ROWS]
    return AskOutcome(answer=answer, result=result, chart=chart, summary=summary,
                      attempts=len(deps.attempts), seconds=round(time.perf_counter() - started, 1))
