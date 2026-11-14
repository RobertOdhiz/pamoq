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
