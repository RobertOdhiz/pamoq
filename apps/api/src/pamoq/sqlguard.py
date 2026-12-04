"""Validates AI-written SQL before it runs.

Defence in depth: this is the first layer. The query also runs as the tenant's read-only role
(only its own schema, read-only transactions, statement timeout), so even a query that slipped
past this check could not write or read another tenant's data.
"""

import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

MAX_ROWS = 5000

# Functions that can sleep, touch files, change settings or reach other servers
BLOCKED_FUNCTIONS = {
    "pg_sleep", "pg_sleep_for", "pg_sleep_until", "pg_read_file", "pg_read_binary_file",
    "pg_ls_dir", "pg_stat_file", "lo_import", "lo_export", "lo_get", "set_config",
    "current_setting", "dblink", "dblink_exec", "pg_terminate_backend", "pg_cancel_backend",
    "pg_reload_conf", "pg_advisory_lock", "query_to_xml", "pg_notify", "txid_current",
}
BLOCKED_SCHEMAS = {"pg_catalog", "information_schema", "public"}
WRITE_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter,
               exp.Command, exp.Grant, exp.TruncateTable, exp.Copy, exp.Set, exp.Use)


class UnsafeSQL(ValueError):
    """Message is written to be fed back to the model so it can fix the query."""


@dataclass
class CheckedSQL:
    sql: str          # what actually runs (row limit applied)
    original: str


def check(sql: str, *, schema: str, allowed_tables: set[str]) -> CheckedSQL:
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise UnsafeSQL("The query is empty.")
    try:
        statements = sqlglot.parse(sql, read="postgres")
    except ParseError as e:
        raise UnsafeSQL(f"The query is not valid PostgreSQL: {str(e).splitlines()[0]}") from None
    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        raise UnsafeSQL("Write exactly one SELECT statement.")
    tree = statements[0]
    if not isinstance(tree, exp.Query):
        raise UnsafeSQL("Only SELECT queries are allowed.")
    for node in tree.walk():
        if isinstance(node, WRITE_NODES):
            raise UnsafeSQL("Only SELECT queries are allowed; the data is read-only.")
        if isinstance(node, exp.Into):
            raise UnsafeSQL("SELECT INTO is not allowed.")
        if isinstance(node, (exp.Anonymous, exp.Func)):
            name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if name in BLOCKED_FUNCTIONS:
                raise UnsafeSQL(f"The function {name}() is not allowed.")

    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name, db = table.name.lower(), (table.db or "").lower()
        if not name and isinstance(table.this, exp.Func):
            raise UnsafeSQL("Table functions are not allowed; query the tables listed.")
        if db and (db in BLOCKED_SCHEMAS or db != schema):
            raise UnsafeSQL(f"Only the tables listed are available (not {db}.{name}).")
        if not db and name in ctes:
            continue
        if name not in allowed_tables:
            listed = ", ".join(sorted(allowed_tables)) or "none"
            raise UnsafeSQL(f"There is no table called {name}. Available tables: {listed}.")

    # ROUND(x, 2) only exists for numeric in Postgres; models write it on floats all the time
    for r in list(tree.find_all(exp.Round)):
        inner = r.this
        if r.args.get("decimals") is not None and not (isinstance(inner, exp.Cast) and inner.to.is_type("decimal")):
            r.set("this", exp.Cast(this=inner, to=exp.DataType.build("NUMERIC")))
    # Empty values never top a ranking: Postgres sorts NULLs first in DESC order by default
    for o in tree.find_all(exp.Ordered):
        if o.args.get("desc"):
            o.set("nulls_first", False)
    limited = f"SELECT * FROM ({tree.sql(dialect='postgres')}) AS answer LIMIT {MAX_ROWS}"
    return CheckedSQL(sql=limited, original=tree.sql(dialect="postgres", pretty=True))


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def unrequested_filters(sql: str, question: str) -> list[str]:
    """Equality filters on text values the question never mentions, e.g. returned = 'no' for
    'Which region had the highest revenue?'. Small models add these 'helpfully' and silently
    change the answer. Date ranges and numeric comparisons are left alone."""
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except ParseError:
        return []
    q = _words(question)
    found = []
    for where in tree.find_all(exp.Where):
        for cond in where.find_all(exp.EQ, exp.NEQ, exp.In):
            col = cond.find(exp.Column)
            literals = [lit for lit in cond.find_all(exp.Literal) if lit.is_string]
            if not col or not literals:
                continue
            col_words = _words(col.name.replace("_", " "))
            value_words = set().union(*(_words(lit.this) for lit in literals))
            if not (col_words & q) and not (value_words & q):
                found.append(cond.sql(dialect="postgres"))
    return found


JoinKey = frozenset  # frozenset({(table, column), (table, column)})


def _aggregated(query: exp.Expression) -> bool:
    return any(True for _ in query.find_all(exp.Group)) or any(True for _ in query.find_all(exp.AggFunc))


def check_joins(sql: str, allowed: set[JoinKey]) -> None:
    """Raw rows of two different tables may only be joined on a confirmed key link. Joining
    aggregated results (per-month or per-category totals of each table) is always fine. Stops the
    model from joining on a column that merely looks related, which silently multiplies rows."""
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except ParseError:
        return  # check() reports parse errors
    ctes = {c.alias_or_name.lower(): c.this for c in tree.find_all(exp.CTE)}

    for select in tree.find_all(exp.Select):
        joins = select.args.get("joins") or []
        if not joins:
            continue
        frm = select.args.get("from_") or select.args.get("from")
        sources = [frm.this] if frm else []
        sources += [j.this for j in joins]
        raw: dict[str, str] = {}          # alias → base table, for sources that are raw rows
        for s in sources:
            if isinstance(s, exp.Table):
                name = s.name.lower()
                if name in ctes:
                    if not _aggregated(ctes[name]):
                        raw[s.alias_or_name.lower()] = f"cte:{name}"
                    continue
                raw[s.alias_or_name.lower()] = name
            elif isinstance(s, exp.Subquery) and not _aggregated(s.this):
                raw[s.alias_or_name.lower()] = f"subquery:{s.alias_or_name.lower()}"
        if len(set(raw.values())) < 2:
            continue
        for j in joins:
            alias = j.this.alias_or_name.lower()
            if alias not in raw:
                continue                  # joining an aggregate: fine
            on = j.args.get("on")
            if on is None:
                raise UnsafeSQL("Every join needs an ON condition using a confirmed link between the tables.")
            ok = False
            for eq in on.find_all(exp.EQ):
                lc, rc = eq.left.find(exp.Column), eq.right.find(exp.Column)
                if not lc or not rc or not lc.table or not rc.table:
                    continue
                lt, rt = raw.get(lc.table.lower()), raw.get(rc.table.lower())
                if lt and rt and lt != rt and JoinKey({(lt, lc.name), (rt, rc.name)}) in allowed:
                    ok = True
            if not ok:
                raise UnsafeSQL(
                    "These tables may only be joined row to row on a confirmed link (see the list of links), "
                    "with both columns written as alias.column. To compare tables without a confirmed link, "
                    "aggregate each table separately in a CTE (GROUP BY month or category) and join the totals.")


# On someone's own database, a function call could be anything they or an extension defined (one
# that writes, sleeps or opens connections). Only these built-ins are allowed in live queries.
LIVE_FUNCTIONS = (
    exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max, exp.Stddev, exp.StddevPop, exp.StddevSamp,
    exp.Variance, exp.Median, exp.ApproxDistinct, exp.CountIf,
    exp.Cast, exp.TryCast, exp.Coalesce, exp.Nullif, exp.If, exp.Case, exp.Greatest, exp.Least,
    exp.DateTrunc, exp.TimestampTrunc, exp.Extract, exp.TimeToStr, exp.CurrentDate, exp.CurrentTimestamp,
    exp.DateAdd, exp.DateSub, exp.DateDiff, exp.TsOrDsAdd,
    exp.Round, exp.Abs, exp.Ceil, exp.Floor, exp.Sqrt, exp.Pow, exp.Ln, exp.Log, exp.Exp,
    exp.Lower, exp.Upper, exp.Length, exp.Trim, exp.Concat, exp.ConcatWs, exp.Substring, exp.Left,
    exp.Right, exp.StrPosition, exp.Initcap, exp.SplitPart,
    exp.RowNumber, exp.Rank, exp.DenseRank, exp.Lag, exp.Lead, exp.FirstValue, exp.LastValue, exp.Window,
)
LIVE_ANONYMOUS = {"now", "date_part", "to_char", "replace", "position"}


def check_live_functions(sql: str) -> None:
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except ParseError as e:
        raise UnsafeSQL(f"The query is not valid PostgreSQL: {str(e).splitlines()[0]}") from None
    for node in tree.walk():
        if isinstance(node, exp.Anonymous):
            if node.name.lower() not in LIVE_ANONYMOUS:
                raise UnsafeSQL(f"The function {node.name}() can't be used on a live database; use standard "
                                "functions like COUNT, SUM, AVG, date_trunc, COALESCE, ROUND.")
        elif (isinstance(node, exp.Func) and not isinstance(node, LIVE_FUNCTIONS)
              and not isinstance(node, (exp.Connector, exp.Binary, exp.Unary, exp.Predicate))):
            raise UnsafeSQL(f"The function {node.sql_name().lower()}() can't be used on a live database; use "
                            "standard functions like COUNT, SUM, AVG, date_trunc, COALESCE, ROUND.")
