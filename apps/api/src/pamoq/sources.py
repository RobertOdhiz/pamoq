"""Where a dataset's rows are read from: pamoq's warehouse, or the person's own database ("live").

Everything above this layer (the question agents, dashboards, suggestions, the SQL editor) writes
one checked PostgreSQL SELECT against the dataset's pamoq table name, as it always has. A live
dataset's table name is only a handle: here it is mapped to the real table and columns, the query
is translated for MySQL or MongoDB, run read-only on the person's database, and the result cached
for a short time (encrypted) so dashboards don't hit their database on every page load. Rows of a
live dataset are never written to pamoq's warehouse.
"""

import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta

import psycopg
import sqlglot
from sqlglot import exp

from pamoq import ask, autodash, dbconnect, mongosql, sqlguard
from pamoq.ingest import Column

log = logging.getLogger(__name__)

TOP_VALUES = 8   # planner profile (same as planner.TOP_VALUES)


class QueryError(Exception):
    """The database rejected or cancelled a query; the message is fed back to the model."""

    def __init__(self, message: str, timeout: bool = False):
        super().__init__(message)
        self.timeout = timeout


def _q(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


# --- pamoq's warehouse -------------------------------------------------------------------------

class WarehouseSource:
    live = False
    engine = "postgres"

    def __init__(self, settings, vault, tenant: dict):
        self.conninfo = ask.reader_conninfo(settings, vault, tenant)
        self.schema = tenant["slug"]

    def check(self, sql_text: str) -> None:
        return None

    async def run(self, sql_text: str) -> ask.Result:
        try:
            return await ask.run_readonly(self.conninfo, sql_text)
        except psycopg.errors.QueryCanceled:
            raise QueryError("The query took too long; write a simpler, more aggregated query.", timeout=True) from None
        except psycopg.Error as e:
            raise QueryError((e.diag.message_primary if e.diag else None) or str(e).splitlines()[0]) from None

    async def run_many(self, queries: list[str]) -> list[ask.Result | str]:
        return await ask.run_many_readonly(self.conninfo, queries)

    async def dry_run(self, sql_text: str) -> None:
        try:
            await ask.dry_run(self.conninfo, sql_text)
        except psycopg.Error as e:
            raise QueryError((e.diag.message_primary if e.diag else None) or str(e).splitlines()[0]) from None

    async def describe(self, datasets: list[dict]) -> str:
        return await ask.describe_tables(self.conninfo, self.schema, datasets)

    async def profile_sql(self, table: str, columns: list[Column]) -> list[autodash.Profile]:
        async with await psycopg.AsyncConnection.connect(self.conninfo, connect_timeout=5) as conn:
            return await autodash.profile_sql(conn, self.schema, table, columns)

    async def profile_columns(self, table: str, columns: list[Column]) -> dict:
        from pamoq import planner
        async with await psycopg.AsyncConnection.connect(self.conninfo, connect_timeout=5) as conn:
            return await planner.profile_columns(conn, self.schema, table, columns)


# --- the person's own database -----------------------------------------------------------------

class LiveSource:
    """One live connection and its datasets. `datasets`: the connection's datasets, each with
    `remote` = {"table": ..., "schema": ...} and columns carrying their real `remote` name / `path`."""
    live = True

    def __init__(self, svc, tenant: dict, connection: dict, datasets: list[dict]):
        secrets = json.loads(svc.vault.decrypt(connection["secret_enc"])) if connection["secret_enc"] else {}
        self.svc = svc
        self.connection_id = str(connection["id"])
        self.config = connection["config"]
        self.spec = dbconnect.spec_of(self.config)
        self.engine = self.spec.engine
        self.db = dbconnect.engine_for(self.config, secrets, svc.settings.db_allow_private_hosts)
        self.schema = tenant["slug"]
        self.cache_minutes = self.spec.cache_minutes
        self.tables = {d["table_name"]: d for d in datasets}

    # Translation --------------------------------------------------------------------------------
    def _columns(self, table: str) -> dict[str, dict]:
        return {c["name"].lower(): c for c in self.tables[table]["columns"]}

    def check(self, sql_text: str) -> None:
        """Extra safety for someone else's database: only known built-in functions (a user-defined
        function could do anything), and, for MongoDB, a query shape that translates."""
        sqlguard.check_live_functions(sql_text)
        if self.engine == "mongodb":
            try:
                self.prepare(sql_text)
            except mongosql.Unsupported as e:
                raise sqlguard.UnsafeSQL(str(e)) from None

    def prepare(self, sql_text: str):
        """pamoq's SQL (on the handle names) → what runs on the database."""
        if self.engine == "mongodb":
            collections = {}
            for name, ds in self.tables.items():
                collections[name] = {c["name"]: mongosql.Column(c["name"], c.get("path") or c.get("remote") or c["name"],
                                                                c["type"]) for c in ds["columns"]}
            pipeline = mongosql.translate(sql_text, collections)
            pipeline.collection = self.tables[pipeline.collection]["remote"]["table"]
            return pipeline
        tree = sqlglot.parse_one(sql_text, read="postgres")
        aliases: dict[str, str] = {}
        for t in tree.find_all(exp.Table):
            if t.name in self.tables:
                aliases[(t.alias_or_name or t.name).lower()] = t.name
                remote = self.tables[t.name]["remote"]
                t.set("this", exp.to_identifier(remote["table"], quoted=True))
                t.set("db", exp.to_identifier(remote.get("schema") or self.spec.schema_name, quoted=True))
        known = {name: self._columns(name) for name in self.tables}
        for col in tree.find_all(exp.Column):
            owner = aliases.get((col.table or "").lower()) if col.table else None
            candidates = [known[owner]] if owner else [known[t] for t in aliases.values()]
            for cols in candidates:
                c = cols.get(col.name.lower())
                if c:
                    col.set("this", exp.to_identifier(c.get("remote") or c["name"], quoted=True))
                    break
        if self.engine == "mysql":
            return _to_mysql(tree)
        return tree.sql(dialect="postgres")

    # Running ------------------------------------------------------------------------------------
    def _key(self, sql_text: str) -> str:
        return hashlib.sha256(f"{self.connection_id}\n{sql_text}".encode()).hexdigest()

    async def _cached(self, keys: list[str]) -> dict[str, ask.Result]:
        if not self.cache_minutes:
            return {}
        async with self.svc.app_db.connection() as conn:
            rows = await (await conn.execute(
                "SELECT key, payload_enc FROM live_cache WHERE key = ANY(%s) AND expires_at > now()", (keys,))).fetchall()
        out = {}
        for r in rows:
            try:
                out[r["key"]] = ask.Result(**json.loads(self.svc.vault.decrypt(r["payload_enc"])))
            except (ValueError, TypeError):
                continue
        return out

    async def _store(self, items: dict[str, ask.Result]) -> None:
        if not self.cache_minutes or not items:
            return
        expires = datetime.now(UTC) + timedelta(minutes=self.cache_minutes)
        async with self.svc.app_db.connection() as conn:
            for key, r in items.items():
                payload = self.svc.vault.encrypt(json.dumps(
                    {"columns": r.columns, "types": r.types, "rows": r.rows[:ask.UI_ROWS * 10], "sql": r.sql, "ms": r.ms}))
                await conn.execute(
                    "INSERT INTO live_cache (key, connection_id, payload_enc, expires_at) VALUES (%s,%s,%s,%s) "
                    "ON CONFLICT (key) DO UPDATE SET payload_enc = EXCLUDED.payload_enc, expires_at = EXCLUDED.expires_at",
                    (key, self.connection_id, payload, expires))

    async def run_many(self, queries: list[str]) -> list[ask.Result | str]:
        """Results (or an error message) per query: cached ones from the encrypted cache, the rest run
        together in one read-only session on the database."""
        keys = [self._key(q) for q in queries]
        hits = await self._cached(keys)
        out: list[ask.Result | str | None] = [hits.get(k) for k in keys]
        ready, where = [], []
        for i, q in enumerate(queries):
            if out[i] is not None:
                continue
            try:
                self.check(q)
                ready.append(self.prepare(q))
                where.append(i)
            except (sqlguard.UnsafeSQL, mongosql.Unsupported, sqlglot.errors.ParseError) as e:
                out[i] = str(e)
        new = {}
        for i, r in zip(where, await self.db.run_many(ready) if ready else [], strict=True):
            if isinstance(r, ask.Result):
                r.sql = queries[i]
                new[keys[i]] = r
            out[i] = r
        await self._store(new)
        for r in out:
            if isinstance(r, ask.Result):
                r.rows = r.rows[:ask.UI_ROWS]
        return out  # type: ignore[return-value]

    async def run(self, sql_text: str) -> ask.Result:
        r = (await self.run_many([sql_text]))[0]
        if isinstance(r, str):
            raise QueryError(r, timeout="timeout" in r.lower() or "exceeded" in r.lower() or "cancel" in r.lower())
        return r

    async def dry_run(self, sql_text: str) -> None:
        try:
            self.check(sql_text)
            prepared = self.prepare(sql_text)
        except (sqlguard.UnsafeSQL, mongosql.Unsupported) as e:
            raise QueryError(str(e)) from None
        r = (await self.db.run_many([prepared], explain=True))[0]
        if isinstance(r, str):
            raise QueryError(r)

    # Describing and profiling (plain SQL, so it runs through the same translation) -------------
    async def describe(self, datasets: list[dict]) -> str:
        parts = []
        for ds in datasets:
            t = f"{_q(self.schema)}.{_q(ds['table_name'])}"
            analysis = ds.get("analysis") or {}
            understood = {a["name"]: a for a in analysis.get("columns", [])}
            chosen = set(ds.get("analysis_columns") or [c["name"] for c in ds["columns"]])
            cols = [c for c in ds["columns"] if c["name"] in chosen]
            queries = []
            for c in cols:
                if c["type"] in ("text", "boolean"):
                    queries.append(f"SELECT CAST({_q(c['name'])} AS TEXT) AS v, COUNT(*) AS n FROM {t} "
                                   f"WHERE {_q(c['name'])} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT {ask.SAMPLE_VALUES + 1}")
                else:
                    queries.append(f"SELECT MIN({_q(c['name'])}) AS lo, MAX({_q(c['name'])}) AS hi FROM {t}")

            results = await self.run_many(queries)
            lines = [(f'Table {ds["table_name"]}  -- "{ds["name"]}", {ds.get("row_count") or 0} rows'
                      f' (in {dbconnect.ENGINES[self.engine]["title"]}, read live)')]
            if analysis.get("summary"):
                lines.append(f"  -- About this data: {analysis['summary']}")
            for c, r in zip(cols, results, strict=True):
                hint = ""
                if isinstance(r, ask.Result) and r.rows:
                    if c["type"] in ("text", "boolean"):
                        vals = [str(row[0]) for row in r.rows]
                        more = ", ..." if len(vals) > ask.SAMPLE_VALUES else ""
                        hint = "values: " + ", ".join(repr(v[:40]) for v in vals[:ask.SAMPLE_VALUES]) + more
                    else:
                        lo, hi = r.rows[0]
                        hint = f"range: {lo} to {hi}"
                        if c["type"] in ("date", "timestamp") and lo and hi:
                            try:
                                hint += ask.grain_hint(datetime.fromisoformat(str(lo)[:19]), datetime.fromisoformat(str(hi)[:19]))
                            except ValueError:
                                pass
                label = f'  -- "{c["label"]}"' if c["label"] != c["name"] else ""
                a = understood.get(c["name"])
                meaning = f'  [{a["role"]}: {a.get("display_name") or ""}. {a.get("reason") or ""}]' if a and a.get("role") else ""
                lines.append(f"  {c['name']} {c['type']}{label}  {hint}{meaning}".rstrip())
            parts.append("\n".join(lines))
        if self.engine == "mongodb":
            parts.append("Note: " + mongosql.SHAPE_HELP)
        return "\n\n".join(parts)

    async def profile_sql(self, table: str, columns: list[Column]) -> list[autodash.Profile]:
        t = f"{_q(self.schema)}.{_q(table)}"
        queries = [f"SELECT COUNT(*) AS n FROM {t}"]
        for c in columns:
            o = _orderable(c)
            queries.append(f"SELECT COUNT(DISTINCT {_q(c.name)}) AS d, MIN({o}) AS lo, MAX({o}) AS hi FROM {t}")
        results = await self.run_many(queries)
        total = _first(results[0]) or 0
        out = []
        for c, r in zip(columns, results[1:], strict=True):
            row = r.rows[0] if isinstance(r, ask.Result) and r.rows else [0, None, None]
            p = autodash.Profile(name=c.name, label=c.label, type=c.type, distinct=int(row[0] or 0), rows=int(total))
            if c.type in ("date", "timestamp"):
                p.min, p.max = (str(row[1]) if row[1] is not None else None), (str(row[2]) if row[2] is not None else None)
            out.append(p)
        return out

    async def profile_columns(self, table: str, columns: list[Column]) -> dict:
        """The planner's profile, without keeping any values: only counts and ranges are stored, and
        the top values the model reads are used for planning and not saved."""
        t = f"{_q(self.schema)}.{_q(table)}"
        queries = [f"SELECT COUNT(*) AS n FROM {t}"]
        for c in columns:
            n, o = _q(c.name), _orderable(c)
            queries.append(f"SELECT COUNT({n}) AS filled, COUNT(DISTINCT {n}) AS d, MIN({o}) AS lo, MAX({o}) AS hi, "
                           f"AVG(LENGTH(CAST({n} AS TEXT))) AS l FROM {t}")
            queries.append(f"SELECT CAST({n} AS TEXT) AS v, COUNT(*) AS c FROM {t} WHERE {n} IS NOT NULL "
                           f"GROUP BY 1 ORDER BY 2 DESC LIMIT {TOP_VALUES}")
        results = await self.run_many(queries)
        rows = int(_first(results[0]) or 0)
        out = []
        for i, c in enumerate(columns):
            stats, top = results[1 + 2 * i], results[2 + 2 * i]
            s = stats.rows[0] if isinstance(stats, ask.Result) and stats.rows else [0, 0, None, None, None]
            out.append({
                "name": c.name, "header": c.label, "type": c.type, "rows": rows,
                "filled_pct": round(100 * (s[0] or 0) / rows) if rows else 0,
                "distinct": int(s[1] or 0), "min": None if s[2] is None else str(s[2]),
                "max": None if s[3] is None else str(s[3]), "avg_text_length": int(s[4] or 0),
                "top_values": [(str(v)[:60], n) for v, n in top.rows] if isinstance(top, ask.Result) else [],
            })
        return {"rows": rows, "columns": out}


def _orderable(c: Column) -> str:
    # MIN/MAX don't exist for booleans in PostgreSQL
    return f"CAST({_q(c.name)} AS TEXT)" if c.type == "boolean" else _q(c.name)


def _first(r) -> object:
    return r.rows[0][0] if isinstance(r, ask.Result) and r.rows and r.rows[0] else None


def _to_mysql(tree: exp.Expression) -> str:
    """PostgreSQL → MySQL, with the cases sqlglot's own translation gets wrong for analysis:
    date_trunc (it anchors on year 0), NUMERIC without precision (MySQL makes it DECIMAL(10,0) and
    rounds every total to a whole number) and NULLS LAST (MySQL already sorts NULLs that way)."""
    def fix(node):
        if isinstance(node, (exp.DateTrunc, exp.TimestampTrunc)):
            unit = (node.args.get("unit").name if node.args.get("unit") is not None else "month").lower()
            x = node.this.sql(dialect="mysql")
            sql_text = {
                "day": f"DATE({x})",
                "week": f"DATE_SUB(DATE({x}), INTERVAL WEEKDAY({x}) DAY)",
                "month": f"DATE_FORMAT({x}, '%Y-%m-01')",
                "quarter": f"MAKEDATE(YEAR({x}), 1) + INTERVAL (QUARTER({x}) - 1) QUARTER",
                "year": f"MAKEDATE(YEAR({x}), 1)",
                "hour": f"DATE_FORMAT({x}, '%Y-%m-%d %H:00:00')",
            }.get(unit)
            if sql_text is None:
                return node
            if unit == "month":
                sql_text = f"CAST({sql_text} AS DATE)"
            return sqlglot.parse_one(sql_text, read="mysql")
        if isinstance(node, exp.Cast) and node.to.this in (exp.DataType.Type.DECIMAL, exp.DataType.Type.BIGDECIMAL) \
                and not node.to.expressions:
            node.set("to", exp.DataType.build("DOUBLE"))
        if isinstance(node, exp.Ordered):
            # MySQL's own order (empty values first ascending, last descending): no CASE emulation, which
            # would repeat the grouped expression and trip only_full_group_by
            node.set("nulls_first", not node.args.get("desc"))
        return node
    _refer_to_select(tree)
    return tree.transform(fix).sql(dialect="mysql")


def _refer_to_select(tree: exp.Expression) -> None:
    """MySQL (only_full_group_by) can't tell that `GROUP BY 1 … ORDER BY date_trunc(…)` are the same
    expression. Point GROUP BY and ORDER BY items that repeat a SELECT expression at its position."""
    for select in tree.find_all(exp.Select):
        bare = [e.this if isinstance(e, exp.Alias) else e for e in select.expressions]
        for clause in ("group", "order"):
            node = select.args.get(clause)
            if node is None:
                continue
            for item in node.expressions:
                target = item.this if isinstance(item, exp.Ordered) else item
                if isinstance(target, exp.Literal) or isinstance(target, exp.Column) and not isinstance(target.this, exp.Identifier):
                    continue
                for i, b in enumerate(bare):
                    if target == b and not isinstance(b, exp.Column):
                        target.replace(exp.Literal.number(i + 1))
                        break


# --- choosing the source -----------------------------------------------------------------------

async def for_datasets(svc, tenant: dict, datasets: list[dict]):
    """The source that holds these datasets. Live datasets from one connection run on that database;
    pamoq's own tables run on the warehouse. The two can't be joined in one query."""
    live = {str(d["connection_id"]) for d in datasets if d.get("source") == "live"}
    if not live:
        return WarehouseSource(svc.settings, svc.vault, tenant)
    if len(live) > 1 or any(d.get("source") != "live" for d in datasets):
        raise QueryError("Data read live from a database can only be asked about on its own, not combined with other data.")
    connection_id = live.pop()
    async with svc.app_db.connection() as conn:
        connection = await (await conn.execute(
            "SELECT * FROM connections WHERE id = %s AND tenant_id = %s", (connection_id, tenant["id"]))).fetchone()
        siblings = await (await conn.execute(
            "SELECT * FROM datasets WHERE connection_id = %s", (connection_id,))).fetchall()
    if not connection:
        raise QueryError("The database connection for this data was removed.")
    return LiveSource(svc, tenant, connection, list(siblings))


async def purge_cache(svc) -> None:
    async with svc.app_db.connection() as conn:
        await conn.execute("DELETE FROM live_cache WHERE expires_at < now()")


