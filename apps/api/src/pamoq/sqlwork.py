"""Write-your-own-SQL: check a query precisely (with line and column), suggest improvements, run it.

The same protections as AI-written queries apply: one SELECT, own tables only, no risky functions,
a read-only role, a read-only transaction that is always rolled back, time and row limits. Checking
never executes anything: PostgreSQL plans the query with EXPLAIN, which finds syntax errors, unknown
tables and columns and type mistakes, with the exact position of each.
"""

import re
from dataclasses import asdict, dataclass, field

import psycopg
import sqlglot
from pydantic import BaseModel, Field
from sqlglot.errors import ParseError

from pamoq import ask, sqlguard
from pamoq.config import Settings

EXPLAIN = "EXPLAIN "


@dataclass
class Problem:
    message: str
    line: int | None = None       # 1-based
    col: int | None = None        # 1-based
    start: int | None = None      # 0-based character offsets in the user's text
    end: int | None = None
    kind: str = "error"           # error | safety | warning


@dataclass
class CheckResult:
    ok: bool
    problems: list[Problem] = field(default_factory=list)

    def public(self) -> dict:
        return {"ok": self.ok, "problems": [asdict(p) for p in self.problems]}


def position(text: str, offset: int) -> tuple[int, int]:
    """0-based offset → (line, col), both 1-based."""
    before = text[:offset]
    return before.count("\n") + 1, offset - (before.rfind("\n") + 1) + 1


def _word_end(text: str, start: int) -> int:
    end = start
    while end < len(text) and (text[end].isalnum() or text[end] in "_.\"'"):
        end += 1
    return max(end, start + 1)


def _at(text: str, offset: int, message: str, kind: str = "error") -> Problem:
    offset = max(0, min(offset, max(len(text) - 1, 0)))
    line, col = position(text, offset)
    return Problem(message, line, col, offset, _word_end(text, offset), kind)


def _find(text: str, needle: str) -> int | None:
    i = text.lower().find(needle.lower())
    return i if i >= 0 else None


async def check(conninfo: str, sql_text: str, schema: str, tables: set[str],
                confirmed_joins: set, source=None) -> tuple[CheckResult, sqlguard.CheckedSQL | None]:
    """`source`: a live database (see sources.LiveSource); its own rules and dry run apply instead of
    the warehouse's EXPLAIN."""
    text = sql_text.rstrip().rstrip(";")
    if not text.strip():
        return CheckResult(False, [Problem("Write a SELECT query.")]), None
    # 1. Safety rules (same as for the AI)
    try:
        checked = sqlguard.check(text, schema=schema, allowed_tables=tables)
    except sqlguard.UnsafeSQL as e:
        msg = str(e)
        cause = getattr(e, "__cause__", None)
        if isinstance(cause, ParseError) and cause.errors:
            err = cause.errors[0]
            line, col = err.get("line") or 1, err.get("col") or 1
            offset = sum(len(lin) + 1 for lin in text.split("\n")[: line - 1]) + max(col - 1, 0)
            return CheckResult(False, [_at(text, offset, msg)]), None
        # Syntax errors carry "Line 2, Col: 23" in the message
        pos = re.search(r"Line (\d+), Col: (\d+)", msg)
        if pos:
            line, col = int(pos.group(1)), int(pos.group(2))
            lines = text.split("\n")
            offset = sum(len(lin) + 1 for lin in lines[: line - 1]) + max(col - 1, 0)
            # sqlglot points just after the bad token; step back to its start
            while 0 < offset <= len(text) and (text[offset - 1].isalnum() or text[offset - 1] in "_\""):
                offset -= 1
            clean = re.sub(r"\s*Line \d+, Col: \d+\.?", "", msg).replace(
                "Invalid expression / Unexpected token",
                "Unexpected word here. Check the word just before it, e.g. a misspelled FROM, or a missing comma")
            return CheckResult(False, [_at(text, offset, clean)]), None
        # Point at the offending table, function or schema where the message names one
        m = re.search(r"table called (\w+)|function (\w+)\(\)|\(not ([\w.]+)\)", msg)
        name = next((g for g in m.groups() if g), None) if m else None
        where = _find(text, name) if name else None
        return CheckResult(False, [_at(text, where, msg, "safety") if where is not None else Problem(msg, kind="safety")]), None
    # 2. PostgreSQL plans it without running it: exact positions for syntax and name errors
    if source is not None and source.live:
        from pamoq.sources import QueryError
        try:
            source.check(text)
            await source.dry_run(checked.sql)
        except sqlguard.UnsafeSQL as e:
            return CheckResult(False, [Problem(str(e), kind="safety")]), None
        except QueryError as e:
            message = str(e).lower()
            if getattr(source, "engine", None) == "mysql" and (
                    "lacking privileges for underlying table" in message
                    or ("explain" in message and "denied" in message)):
                return CheckResult(True, [Problem(
                    "MySQL denied EXPLAIN access, so pamoq skipped the plan check. The query will still need SELECT permission when you run it.",
                    kind="warning")]), checked
            return CheckResult(False, [Problem(f"The database rejected it: {e}")]), None
    else:
        failed = await _dry_run_problem(conninfo, text)
        if failed:
            return CheckResult(False, [failed]), None
    # 3. Warnings: things that run but may not be what was meant
    problems: list[Problem] = []
    try:
        sqlguard.check_joins(text, confirmed_joins)
    except sqlguard.UnsafeSQL:
        i = _find(text, " join ")
        problems.append(_at(text, (i + 1) if i is not None else 0,
                            "This joins two datasets on columns that aren't a confirmed link, which can count "
                            "rows twice. Check the join, or confirm the link on the Compare page.", "warning"))
    tree = sqlglot.parse_one(text, read="postgres")
    if not tree.args.get("limit") and not any(True for _ in tree.find_all(sqlglot.exp.AggFunc)):
        problems.append(Problem(f"No LIMIT and no aggregation: at most {sqlguard.MAX_ROWS:,} rows will be returned.",
                                kind="warning"))
    return CheckResult(True, problems), checked


async def _dry_run_problem(conninfo: str, text: str) -> Problem | None:
    try:
        await ask.dry_run(conninfo, text)
    except psycopg.Error as e:
        diag = e.diag
        msg = (diag.message_primary if diag else None) or str(e).splitlines()[0]
        hint = diag.message_hint if diag else None
        pos = int(diag.statement_position) - 1 - len(EXPLAIN) if diag and diag.statement_position else None
        p = _at(text, pos, msg) if pos is not None and pos >= 0 else Problem(msg)
        if hint:
            p.message += f". {hint}"
        return p
    return None


class Suggestion(BaseModel):
    message: str = Field(description="One short, specific improvement or likely mistake")
    line: int | None = Field(default=None, description="1-based line the suggestion is about, if any")


class Suggestions(BaseModel):
    suggestions: list[Suggestion] = Field(default_factory=list, max_length=6)
    improved_sql: str | None = Field(default=None, description="The full improved query, or null if it's already good")


SUGGEST = """\
You review a PostgreSQL SELECT query a user wrote against the tables below. Point out likely
mistakes and concrete improvements: wrong aggregation (MAX instead of SUM for totals, summing IDs or
phone numbers), missing GROUP BY columns, joins that can duplicate rows, NULL handling in rankings
(NULLS LAST), filters that drop data unintentionally, division by zero, readability (aliases), and
performance (filter before joining). Give at most 6 short suggestions with the line they refer to.
If the query is fine, say so in one suggestion and return improved_sql as null. Otherwise return the
full improved query. Never suggest anything that writes data."""


NONEXISTENT = re.compile(r"(does not|doesn't|do not|don't) exist|no such (column|table)|unknown (column|table)|undefined (column|table)|not (found|present) in", re.IGNORECASE)


async def suggest(settings: Settings, described: str, sql_text: str, valid: bool = False) -> Suggestions:
    """`valid`: PostgreSQL already accepted the query, so claims that a column or table is missing are
    the model's mistake and are dropped."""
    from pydantic_ai import Agent

    numbered = "\n".join(f"{i + 1}: {line}" for i, line in enumerate(sql_text.split("\n")))
    agent = Agent(ask.make_model(settings), output_type=ask.output_spec(settings, Suggestions),
                  instructions=f"{SUGGEST}\n\n{described}", retries=1)
    out = (await agent.run(f"Query (line numbers added):\n{numbered}")).output
    if valid:
        out.suggestions = [x for x in out.suggestions if not NONEXISTENT.search(x.message)]
    if out.improved_sql:
        try:
            sqlguard.check(out.improved_sql, schema="_", allowed_tables=set())
        except sqlguard.UnsafeSQL as e:
            if "Only SELECT" in str(e) or "exactly one" in str(e):
                out.improved_sql = None   # never offer a non-SELECT "improvement"
    return out
