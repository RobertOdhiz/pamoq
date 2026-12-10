"""Answering a question with a team of agents that check each other.

  1. Writer      question → SQL, plus what it computes and the result shape to expect
  2. Checker     hard gates (one read-only SELECT, own tables, no risky functions, joins only on
                 confirmed dataset links, no unrequested filters) → dry run with EXPLAIN (validated against the real tables, never executed)
                 → an AI review of the logic. Any problem goes back to the writer.
  3. Executor    runs the approved query as the read-only role, in a READ ONLY transaction that is
                 always rolled back, with a time and row limit. Nothing is ever committed.
  4. Verifier    does the result actually answer the question? If not, back to the writer.
  5. Presenter   chart type, axes, title and a one-sentence answer pamoq can draw (validated against
                 the real result columns).

The data steward (planner.py) runs at import and gives every agent each column's meaning.
"""

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent

from pamoq import ask, model_providers, sqlguard
from pamoq.config import Settings
from pamoq.security import Vault

log = logging.getLogger(__name__)

MAX_ROUNDS = 3
RESULT_SAMPLE = 20


def _mysql_explain_permission_error(source, error: Exception) -> bool:
    message = str(error).lower()
    return getattr(source, "engine", None) == "mysql" and (
        "lacking privileges for underlying table" in message
        or ("explain" in message and "denied" in message)
    )


# --- What each agent returns --------------------------------------------------------------------------

class Draft(BaseModel):
    sql: str = Field(description="One PostgreSQL SELECT query that answers the question")
    intent: str = Field(description="In plain words, what the query computes")
    expected: str = Field(description="The result shape to expect, e.g. 'one row per region with total sales'")


class Review(BaseModel):
    approved: bool
    issues: list[str] = Field(default_factory=list, description="Concrete problems; empty if approved")


class Verdict(BaseModel):
    answers_question: bool
    problem: str | None = Field(default=None, description="What's wrong with the result, if anything")


class Presentation(BaseModel):
    summary: str = Field(description="One short, plain sentence answering the question with the key number(s)")
    title: str = Field(description="Short, specific chart title (at most 7 words), no numbers: the data refreshes")
    subtitle: str = Field(default="", description="One short line saying exactly what the chart shows, e.g. 'Total sales (KES) per branch, highest first'")
    chart: Literal["number", "bar", "line", "pie", "table"]
    x: str | None = Field(default=None, description="Result column for the category or date axis")
    y: list[str] = Field(default_factory=list, description="Numeric result column(s) to plot")


# --- The agents --------------------------------------------------------------------------------------

def _agent(settings: Settings, out, instructions: str) -> Agent:
    return Agent(ask.make_model(settings), output_type=ask.output_spec(settings, out),
                 instructions=instructions, retries=2)


WRITER = ask.INSTRUCTIONS.replace("{tables}", "").rstrip() + """
Also say in plain words what your query computes (intent) and what the result should look like (expected).
When several tables are listed, use each table's "About this data" summary to identify which table
or tables contain the facts needed to answer the question. Choose the table from that evidence before
writing SQL. Use multiple tables only when the question needs information from more than one table,
and only join them using the confirmed links provided. If no table summary fits, inspect the listed
columns and their meanings before deciding. If you receive feedback from reviewers, fix exactly those problems."""

REVIEWER = """\
You review a SQL query written to answer a business question, BEFORE it runs. Approve it only if:
- it uses the right table and columns for the question (check the column meanings given),
- the aggregation fits (sum amounts, count records, never sum phone numbers or IDs),
- it groups by what the question asks about, and orders/limits correctly for "top"/"highest" questions,
- "highest/most/top <category> by <amount>" ranks the TOTAL per category (SUM), not the single largest
  row (MAX), unless the question asks for a single order/sale; reject MAX in that case,
- it doesn't filter rows the question didn't ask to filter,
- with several tables: raw rows are joined only on the confirmed links listed (using the exact join
  expressions given); anything else is compared by aggregating each table separately first,
- it would return what the writer's "expected" says.
Return approved=false with concrete issues if anything is wrong. Don't nitpick style."""

VERIFIER = """\
You check a query RESULT against the question it was meant to answer. answers_question=true only if
the columns and rows actually answer it (right grouping, plausible numbers, not empty unless that is
the true answer, a ranking question returns a ranking). Otherwise explain the problem briefly."""

PRESENTER = """\
You turn a verified query result into something pamoq can display.
- summary: ONE short plain sentence that answers the question with the key number(s), thousands
  separators, no SQL, no markdown. Never add a currency symbol or code unless the column name or the
  values show the currency (e.g. "sales_kes", "KES 1,200"); otherwise write the plain number.
- chart: number (single value), line (values over dates), bar (comparing categories),
  pie (share of a whole, 6 or fewer slices), table (lists of records or many columns).
- title: what the chart is about, in the business's words, at most 7 words, NO numbers (the chart is
  re-run with fresh data later). subtitle: one line on what exactly is measured and how (total,
  average, count; grouped by what; any limit).
- x: the result column for categories or dates (null for number/table); y: the numeric result columns.
Use only column names that appear in the result. Write in the same language as the question."""


@dataclass
class Check:
    agent: str
    status: Literal["passed", "revised", "failed", "skipped"]
    note: str = ""


@dataclass
class Outcome:
    question: str
    draft: Draft
    result: ask.Result
    presentation: Presentation
    chart: str
    checks: list[Check] = field(default_factory=list)
    rounds: int = 1
    seconds: float = 0.0
    warning: str | None = None   # set when a checker still had doubts after the last round


class Failed(Exception):
    def __init__(self, message: str, checks: list[Check]):
        super().__init__(message)
        self.checks = checks


def _sample(result: ask.Result) -> str:
    rows = [result.columns] + result.rows[:RESULT_SAMPLE]
    return f"{len(result.rows)} row(s). Header first: {rows}"


def _compact_schema(datasets: list[dict]) -> str:
    """Keep every available column, without sending large samples and planner prose for every table."""
    parts = []
    for ds in datasets:
        lines = [f'Table {ds["table_name"]} -- "{ds["name"]}", {ds.get("row_count") or 0} rows']
        summary = (ds.get("analysis") or {}).get("summary")
        if summary:
            lines.append(f"  -- About this data: {summary}")
        for col in ds["columns"]:
            label = f' -- "{col["label"]}"' if col["label"] != col["name"] else ""
            lines.append(f'  {col["name"]} {col["type"]}{label}')
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def _oversized(error: BaseException) -> bool:
    if getattr(error, "status_code", None) == 413 or "payload too large" in str(error).lower():
        return True
    nested = list(getattr(error, "exceptions", ()))
    if error.__cause__ is not None:
        nested.append(error.__cause__)
    return any(_oversized(item) for item in nested)


def _present_fallback(question: str, draft: Draft, result: ask.Result) -> Presentation:
    return Presentation(summary=draft.intent, title=question[:80], chart=ask.fit_chart("table", result))


# Letters from other scripts (Cyrillic, Arabic, CJK…). Small multilingual models sometimes switch
# language mid-answer; a question asked in English gets its title and summary in English.
OTHER_SCRIPT = re.compile(r"[\u0370-\u1FFF\u2E80-\u9FFF\uAC00-\uD7AF\uF900-\uFAFF\uFF00-\uFFEF]")


def _foreign(text: str, question: str) -> bool:
    return bool(OTHER_SCRIPT.search(text or "")) and not OTHER_SCRIPT.search(question)


def _validate_presentation(p: Presentation, result: ask.Result, question: str = "",
                           intent: str = "") -> str:
    """The presenter's choice, corrected to what the result can really show."""
    title = p.title.strip().rstrip(".")
    if (not title or len(title) > 60 or re.search(r"\d", re.sub(r"\b(19|20)\d{2}\b", "", title))
            or _foreign(title, question)):
        q = question.strip().rstrip("?")[:60]          # numbers in titles go stale when pinned
        p.title = q[:1].upper() + q[1:]
    if _foreign(p.subtitle, question):
        p.subtitle = ""
    if _foreign(p.summary, question):
        p.summary = intent if intent and not _foreign(intent, question) else p.title
    p.subtitle = p.subtitle.strip().rstrip(".")[:110]
    # Small models add "$" to any amount; keep a currency only when the question or columns name one
    hints = f"{question} {' '.join(result.columns)}".lower()
    if not re.search(r"\$|usd|dollar", hints):
        p.summary = re.sub(r"(?<![A-Za-z])(US)?\$\s?(?=\d)", "", p.summary)
    p.summary = re.sub(r"(\d)\.0\b", r"\1", p.summary)        # "27,139,640.0" → "27,139,640"
    cols = set(result.columns)
    if p.x and p.x not in cols:
        p.x = None
    p.y = [c for c in p.y if c in cols]
    return ask.fit_chart(p.chart, result)


async def answer(settings: Settings, vault: Vault, tenant: dict, datasets: list[dict],
                 question: str, links_text: str = "", allowed_joins: set | None = None,
                 source=None, compact_schema: bool = False) -> Outcome:
    """`links_text` and `allowed_joins` come from confirmed dataset links (workspace questions).
    `source`: where the rows are read (pamoq's warehouse unless the data is a live database)."""
    from pamoq.sources import QueryError, WarehouseSource
    started = time.perf_counter()
    source = source or WarehouseSource(settings, vault, tenant)
    schema = tenant["slug"]
    tables = {d["table_name"] for d in datasets}
    described = _compact_schema(datasets) if compact_schema else await source.describe(datasets)
    if len(datasets) > 1:
        described += "\n\n" + (links_text or "")
    writer = _agent(settings, Draft, f"{WRITER}\n\n{described}")
    reviewer = _agent(settings, Review, f"{REVIEWER}\n\n{described}")
    verifier = _agent(settings, Verdict, VERIFIER)
    checks: list[Check] = []
    feedback: list[str] = []
    draft: Draft | None = None
    result: ask.Result | None = None
    warning: str | None = None

    for rnd in range(1, MAX_ROUNDS + 1):
        last = rnd == MAX_ROUNDS
        prompt = question if not feedback else (
            f"{question}\n\nYour previous query was:\n{draft.sql if draft else ''}\n"
            f"Fix these problems:\n- " + "\n- ".join(feedback))
        try:
            draft = (await writer.run(prompt)).output
        except Exception as e:  # noqa: BLE001
            if _oversized(e):
                checks.append(Check("Writer", "failed", "The model rejected the table schema as too large."))
                raise Failed("The model could not accept the table schema.", checks) from None
            if model_providers.is_unavailable(e):
                raise model_providers.unavailable(settings) from None
            note = "The model rejected the schema as too large." if "413" in str(e) or "payload too large" in str(e).lower() else f"Couldn't produce a query ({e.__class__.__name__})."
            checks.append(Check("Writer", "failed", note))
            continue
        checks.append(Check("Writer", "passed", draft.intent))
        feedback = []

        # Gate 1: deterministic safety (never negotiable, no leniency on the last round)
        try:
            checked = sqlguard.check(draft.sql, schema=schema, allowed_tables=tables)
            source.check(draft.sql)          # live databases: built-in functions only, a shape that runs there
        except sqlguard.UnsafeSQL as e:
            checks.append(Check("Safety gates", "revised", str(e)))
            feedback.append(str(e))
            continue
        try:
            sqlguard.check_joins(draft.sql, allowed_joins or set())
        except sqlguard.UnsafeSQL as e:
            checks.append(Check("Safety gates", "revised", str(e)))
            feedback.append(str(e))
            continue
        extra = sqlguard.unrequested_filters(draft.sql, question)
        if extra and not last:
            msg = f"The question doesn't ask to filter on {', '.join(extra)}; remove that condition."
            checks.append(Check("Safety gates", "revised", msg))
            feedback.append(msg)
            continue
        checks.append(Check("Safety gates", "passed", "One read-only SELECT on your tables only."))

        # Gate 2: dry run against the real tables, without executing
        try:
            await source.dry_run(checked.sql)
        except QueryError as e:
            msg = str(e)
            if _mysql_explain_permission_error(source, e):
                checks.append(Check(
                    "Dry run", "skipped",
                    "MySQL denied EXPLAIN access to an underlying table or view. Continuing to the "
                    "read-only query; the query still must pass the safety gates and database permissions.",
                ))
            else:
                checks.append(Check("Dry run", "revised", msg))
                feedback.append(f"The database rejected the query: {msg}")
                continue
        else:
            checks.append(Check("Dry run", "passed", "Valid against your tables; nothing was run."))

        # Gate 3: AI review of the logic
        try:
            review = (await reviewer.run(
                f"Question: {question}\nSQL:\n{draft.sql}\nWriter says it computes: {draft.intent}\n"
                f"Expected result: {draft.expected}")).output
        except Exception as e:  # noqa: BLE001 - the deterministic gates already passed
            review = Review(approved=True)
            checks.append(Check("Reviewer", "skipped", f"Unavailable ({e.__class__.__name__})."))
        else:
            if not review.approved and review.issues and not last:
                checks.append(Check("Reviewer", "revised", "; ".join(review.issues)))
                feedback.extend(review.issues)
                continue
            if review.approved:
                checks.append(Check("Reviewer", "passed", "Logic matches the question."))
            else:
                checks.append(Check("Reviewer", "failed", "; ".join(review.issues) or "Not satisfied."))
                warning = ("pamoq's reviewer had doubts about how this was calculated: "
                           + "; ".join(review.issues) + ". Check it before relying on it.")

        # Execute: read-only role, read-only transaction, always rolled back
        try:
            result = await source.run(checked.sql)
        except QueryError as e:
            msg = "The query took too long; write a simpler, more aggregated query." if e.timeout else str(e)
            if getattr(source, "engine", None) == "mysql" and (
                "denied to user" in msg.lower() or "access denied" in msg.lower()
            ):
                checks.append(Check(
                    "Executor", "failed",
                    "MySQL denied read access to this table or view. Grant the connected read-only account "
                    "SELECT on the requested object and any required underlying tables, then reconnect.",
                ))
                raise Failed("The connected MySQL account cannot read the table used by this query. "
                             "Check its read-only SELECT grants and reconnect.", checks) from None
            checks.append(Check("Executor", "revised", msg))
            feedback.append(msg if e.timeout else f"Database error: {msg}")
            continue
        result.sql = checked.original
        checks.append(Check("Executor", "passed",
                            f"{len(result.rows):,} row(s), read-only, rolled back, {result.ms} ms."))

        # Verify the result answers the question. An empty result can't be judged from its rows: when the
        # reviewer approved the logic, "nothing matches" is the answer (e.g. "which orders differ?")
        if not result.rows and review.approved:
            checks.append(Check("Verifier", "passed", "No rows match; the reviewed logic stands."))
        elif settings.llm_sees_results:
            try:
                verdict = (await verifier.run(
                    f"Question: {question}\nQuery intent: {draft.intent}\nExpected: {draft.expected}\n"
                    f"Result: {_sample(result)}")).output
            except Exception as e:  # noqa: BLE001
                verdict = Verdict(answers_question=True)
                checks.append(Check("Verifier", "skipped", f"Unavailable ({e.__class__.__name__})."))
            else:
                if not verdict.answers_question and verdict.problem and not last:
                    checks.append(Check("Verifier", "revised", verdict.problem))
                    feedback.append(f"The result doesn't answer the question: {verdict.problem}")
                    continue
                if verdict.answers_question:
                    checks.append(Check("Verifier", "passed", "The result answers the question."))
                else:
                    checks.append(Check("Verifier", "failed", verdict.problem or "Not satisfied."))
                    warning = (f"pamoq's verifier wasn't satisfied with this answer: {verdict.problem} "
                               "Check it before relying on it.")
        else:
            checks.append(Check("Verifier", "skipped", "Results aren't shared with the AI in this workspace."))
        break
    else:
        raise Failed("pamoq couldn't produce a checked answer for that question. Try rephrasing it, "
                     "or mention the column you're interested in.", checks)

    # Present
    if settings.llm_sees_results and result.rows:
        try:
            presentation = (await _agent(settings, Presentation, PRESENTER).run(
                f"Question: {question}\nResult columns: {result.columns}\nResult: {_sample(result)}")).output
            checks.append(Check("Presenter", "passed", "Chart and answer prepared."))
        except Exception as e:  # noqa: BLE001
            presentation = _present_fallback(question, draft, result)
            checks.append(Check("Presenter", "skipped", f"Unavailable ({e.__class__.__name__})."))
    else:
        presentation = _present_fallback(question, draft, result)
        if not result.rows:
            presentation.summary = "There is no data matching that question."
    chart = _validate_presentation(presentation, result, question, draft.intent)
    result.rows = result.rows[:ask.UI_ROWS]
    return Outcome(question=question, draft=draft, result=result, presentation=presentation, chart=chart,
                   checks=checks, rounds=rnd, seconds=round(time.perf_counter() - started, 1),
                   warning=warning)
