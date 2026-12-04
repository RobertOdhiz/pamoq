"""Replicas: a copy of chosen tables from someone's database, kept in sync inside their workspace.

The source is read exactly as in live mode (dbconnect: a read-only account, read-only sessions,
verified TLS). The copy lives in the workspace's own warehouse schema, owned by its loader role,
like any synced sheet. Each table is kept in sync the lightest way it allows:

- change_log  Only what changed, from the database's own change feed. MongoDB: change streams (a
              replica set and the plain read role are enough). PostgreSQL: logical decoding through
              a replication slot, when the owner has set it up (see the docs); pamoq reads the feed
              with SQL functions in a read-only session and moves the slot forward only after the
              changes are safely stored here.
- changes     Rows whose "changed at" column (updated_at, modified, ...) moved since the last sync,
              re-reading a 10-minute overlap so slow transactions that commit late aren't missed.
              PostgreSQL tables without such a column use the row version (xmin) instead. Deleted
              rows are found by comparing primary keys once an hour.
- full        Everything is re-read (at most hourly) into a new table that replaces the old one in
              one step, so dashboards never see a half-copied table. Used when a table has no
              primary key or no way to tell what changed.

Applying changes is idempotent (upserts and deletes by primary key, collapsed per key), so reading
the same change twice, or changes from before a copy was taken, always ends in the right state.
Size limits: rows per table and megabytes per workspace (settings), checked while copying.
"""

import asyncio
import contextlib
import datetime as dt
import decimal
import json
import logging
import re
import secrets as pysecrets
import struct
import threading
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from pamoq import dbconnect
from pamoq.dbconnect import DbError, TableInfo
from pamoq.ingest import safe_identifier

log = logging.getLogger(__name__)

BATCH = 5000
OVERLAP = dt.timedelta(minutes=10)
KEY_CHECK_EVERY = dt.timedelta(hours=1)
FULL_EVERY = dt.timedelta(minutes=55)
READ_TIMEOUT_MS = 120_000
LOG_CHUNK = 20_000           # change-log entries read per round
LOG_ROUNDS = 50              # rounds per sync; the rest waits for the next sync
KEY_COLUMN = "_pamoq_id"     # MongoDB's _id, stored as text
SQL_TYPES = {"integer": "bigint", "decimal": "numeric", "boolean": "boolean", "date": "date",
             "timestamp": "timestamp", "text": "text"}
CHANGED_AT = re.compile(r"(?i)^(last_?)?(updated|modified|changed|update|modification)"
                        r"(_?(at|on|time|date|ts|timestamp|datetime))?$")
METHODS = {"change_log": "change log", "changes": "changed rows", "full": "full re-read"}


class ReplicaError(Exception):
    """A problem the person can act on; the message is shown to them."""


class Resync(Exception):
    """The table's copy can't be updated from where it is; copy it again."""


@dataclass
class Table:
    """One replicated table: where it comes from, where it goes, and how it is kept in sync."""
    source: str
    target: str
    columns: list[dict]              # {name, type, remote, path?} in copy order
    keys: list[str]                  # remote names of the primary key
    method: str = "full"
    cursor: str | None = None        # remote name of the changed-at column, or "xmin"
    state: dict = field(default_factory=dict)
    row_count: int | None = None
    bytes: int | None = None
    copied_at: dt.datetime | None = None
    keys_checked_at: dt.datetime | None = None
    resync: bool = False
    stored_columns: list[dict] = field(default_factory=list)

    @property
    def key_names(self) -> list[str]:
        by_remote = {c["remote"]: c["name"] for c in self.columns}
        return [by_remote[k] for k in self.keys]

    def index(self, remote: str) -> int:
        return next(i for i, c in enumerate(self.columns) if c["remote"] == remote)


# --- Values -----------------------------------------------------------------------------------

def coerce(v: Any, typ: str) -> Any:
    """A value from any source (driver objects or change-log text) → the Python value stored in a
    column of `typ`, or None when it doesn't fit (a stray string in a number field, say)."""
    if v is None:
        return None
    try:
        if typ == "text":
            if isinstance(v, (bytes, bytearray, memoryview)):
                return None
            if isinstance(v, (dict, list)):
                return json.dumps(v, default=str)[:100_000]
            if isinstance(v, bool):
                return "true" if v else "false"
            return str(v)
        if typ == "boolean":
            if isinstance(v, bool):
                return v
            if isinstance(v, (bytes, bytearray)):           # MySQL BIT(1)
                return int.from_bytes(v, "big") != 0
            if isinstance(v, (int, float)):
                return v != 0
            s = str(v).strip().lower()
            return True if s in ("t", "true", "1", "yes", "y") else False if s in ("f", "false", "0", "no", "n") else None
        if typ in ("integer", "decimal"):
            if isinstance(v, bool):
                return int(v) if typ == "integer" else None
            if hasattr(v, "to_decimal"):                    # BSON Decimal128
                v = v.to_decimal()
            if isinstance(v, str):
                v = re.sub(r"[^\d.eE+-]", "", v)            # "$1,234.50" → 1234.50
            d = decimal.Decimal(str(v))
            if not d.is_finite():
                return None
            if typ == "decimal":
                return d
            return int(d) if d == d.to_integral_value() else None
        if typ == "date":
            if isinstance(v, dt.datetime):
                return v.date()
            if isinstance(v, dt.date):
                return v
            return dt.date.fromisoformat(str(v).strip()[:10])
        if typ == "timestamp":
            if isinstance(v, dt.datetime):
                return v.astimezone(dt.UTC).replace(tzinfo=None) if v.tzinfo else v
            if isinstance(v, dt.date):
                return dt.datetime(v.year, v.month, v.day)
            s = str(v).strip().replace(" ", "T", 1)
            s = re.sub(r"([+-]\d\d)$", r"\1:00", s)          # PostgreSQL writes +03, Python wants +03:00
            parsed = dt.datetime.fromisoformat(s)
            return parsed.astimezone(dt.UTC).replace(tzinfo=None) if parsed.tzinfo else parsed
    except (ValueError, ArithmeticError, TypeError, OverflowError):
        return None
    return None


def row_of(table: Table, values: list) -> tuple:
    return tuple(coerce(v, c["type"]) for v, c in zip(values, table.columns, strict=True))


def _path(doc: dict, path: str):
    cur: Any = doc
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


# --- Threads → async batches ------------------------------------------------------------------

class _Stopped(Exception):
    pass


async def _threaded(produce: Callable[[Callable[[Any], None]], None]) -> AsyncIterator[Any]:
    """Runs a blocking reader (pymysql, pymongo) in a thread and hands its batches over one at a
    time: the thread waits while a batch is being written, so memory stays at a couple of batches."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=2)
    stop = threading.Event()
    done = object()

    def emit(item):
        if stop.is_set():
            raise _Stopped
        asyncio.run_coroutine_threadsafe(queue.put(item), loop).result()

    def run():
        error = None
        try:
            produce(emit)
        except _Stopped:
            pass
        except BaseException as e:  # noqa: BLE001 - handed to the reader below
            error = e
        if not stop.is_set():
            asyncio.run_coroutine_threadsafe(queue.put((done, error)), loop).result()

    task = loop.run_in_executor(None, run)
    try:
        while True:
            item = await queue.get()
            if isinstance(item, tuple) and len(item) == 2 and item[0] is done:
                if item[1] is not None:
                    raise item[1]
                return
            yield item
    finally:
        stop.set()
        while not task.done():
            with contextlib.suppress(asyncio.QueueEmpty):
                queue.get_nowait()
            await asyncio.sleep(0.01)


# --- Sources ----------------------------------------------------------------------------------

@dataclass
class Described:
    keys: list[str]
    xmin: bool = False        # PostgreSQL plain table: row versions can tell what changed


class PgSource:
    engine = "postgres"

    def __init__(self, db: dbconnect.Postgres):
        self.db, self.spec = db, db.spec

    @contextlib.asynccontextmanager
    async def session(self):
        async with self.db.connect() as conn:
            # Replica reads stream big tables in batches: allow longer statements than live queries
            await conn.execute(f"SET statement_timeout = {READ_TIMEOUT_MS}")
            await conn.execute(f"SET idle_in_transaction_session_timeout = {READ_TIMEOUT_MS}")
            await conn.commit()
            yield conn

    def _name(self, table: str) -> sql.Composable:
        return sql.Identifier(self.spec.schema_name, table)

    async def describe(self, table: str) -> Described:
        async with self.session() as conn:
            row = await (await conn.execute(
                "SELECT c.relkind, (SELECT array_agg(a.attname ORDER BY array_position(i.indkey, a.attnum)) "
                "FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
                "WHERE i.indrelid = c.oid AND i.indisprimary) FROM pg_class c JOIN pg_namespace n "
                "ON n.oid = c.relnamespace WHERE n.nspname = %s AND c.relname = %s",
                (self.spec.schema_name, table))).fetchone()
        if not row:
            return Described([])
        return Described(list(row[1] or []), xmin=row[0] in ("r", "p"))

    async def batches(self, t: Table, columns: list[dict], where: tuple | None = None) -> AsyncIterator[list]:
        cols = sql.SQL(", ").join(sql.Identifier(c["remote"]) for c in columns)
        query = sql.SQL("SELECT {} FROM {}").format(cols, self._name(t.source))
        params: tuple = ()
        if where and where[0] == "cursor":
            query += sql.SQL(" WHERE {} >= %s").format(sql.Identifier(where[1]))
            params = (where[2],)
        elif where and where[0] == "xmin":
            query += sql.SQL(" WHERE xmin::text::bigint >= %s")
            params = (where[1] % 2**32,)
        async with self.session() as conn, conn.transaction(), \
                conn.cursor(name=f"pamoq_{pysecrets.token_hex(4)}") as cur:
            await cur.execute(query, params)
            while rows := await cur.fetchmany(BATCH):
                yield rows

    async def snapshot_xmin(self) -> int:
        """The oldest transaction still running: everything changed by it or later is read next time."""
        async with self.session() as conn:
            return int((await (await conn.execute("SELECT txid_snapshot_xmin(txid_current_snapshot())")).fetchone())[0])

    # --- change log (logical decoding) ---

    async def change_log_problems(self, publication: str) -> tuple[list[str], set[str]]:
        """What stops the change log from working, and which tables the publication covers."""
        problems = []
        async with self.session() as conn:
            q = await (await conn.execute(
                "SELECT current_setting('wal_level'), current_setting('max_slot_wal_keep_size'), "
                "(SELECT rolreplication FROM pg_roles WHERE rolname = current_user), "
                "EXISTS (SELECT 1 FROM pg_publication WHERE pubname = %s)", (publication,))).fetchone()
            wal_level, keep, replication, has_pub = q
            if wal_level != "logical":
                problems.append("the server's wal_level is not 'logical' (set it and restart, see the guide)")
            if keep in ("-1", "-1kB", "-1MB"):
                problems.append("max_slot_wal_keep_size isn't set, so a stalled feed could fill the server's disk "
                                "(set it to a size the disk can spare, e.g. 2GB)")
            if not replication:
                problems.append(f"the account {self.spec.user} doesn't have the REPLICATION attribute")
            if not has_pub:
                problems.append(f"there's no publication called {publication}")
                return problems, set()
            published = await (await conn.execute(
                "SELECT pt.tablename, c.relreplident, EXISTS (SELECT 1 FROM pg_index i WHERE i.indrelid = c.oid "
                "AND (i.indisprimary OR i.indisreplident)) FROM pg_publication_tables pt JOIN pg_namespace n "
                "ON n.nspname = pt.schemaname JOIN pg_class c ON c.relnamespace = n.oid AND c.relname = pt.tablename "
                "WHERE pt.pubname = %s AND pt.schemaname = %s", (publication, self.spec.schema_name))).fetchall()
            pub = await (await conn.execute(
                "SELECT pubupdate OR pubdelete FROM pg_publication WHERE pubname = %s", (publication,))).fetchone()
        keyless = [n for n, ident, has_key in published if pub[0] and (ident == "n" or (ident == "d" and not has_key))]
        if keyless:
            problems.append("the publication includes tables without a primary key (" + ", ".join(keyless[:5]) +
                            "): PostgreSQL now refuses UPDATE and DELETE on them. Remove them from the "
                            f"publication (ALTER PUBLICATION {publication} DROP TABLE …) or give them a primary key")
        return problems, {n for n, *_ in published}

    async def ensure_slot(self, slot: str) -> bool:
        async with self.session() as conn:
            row = await (await conn.execute(
                "SELECT wal_status FROM pg_replication_slots WHERE slot_name = %s", (slot,))).fetchone()
            if row and row[0] == "lost":
                await conn.execute("SELECT pg_drop_replication_slot(%s)", (slot,))
                row = None
            if not row:
                await conn.execute("SELECT pg_create_logical_replication_slot(%s, 'pgoutput')", (slot,))
                await conn.commit()
                return True
            return False

    async def drop_slot(self, slot: str) -> None:
        async with self.session() as conn:
            await conn.execute("SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots "
                               "WHERE slot_name = %s AND NOT active", (slot,))
            await conn.commit()

    async def log_chunks(self, slot: str, publication: str) -> AsyncIterator[tuple[list[tuple], Any]]:
        """Reads the change feed in rounds. Each round yields its messages and the position to move
        the slot to once they are stored; the caller calls advance() after storing them."""
        opts = sql.SQL("'proto_version', '1', 'publication_names', {}").format(sql.Literal(publication))
        for _ in range(LOG_ROUNDS):
            messages, last = [], None
            async with self.session() as conn:
                try:
                    async with conn.transaction(), conn.cursor(name=f"pamoq_{pysecrets.token_hex(4)}") as cur:
                        await cur.execute(sql.SQL(
                            "SELECT lsn, data FROM pg_logical_slot_peek_binary_changes({}, NULL, {}, {})").format(
                                sql.Literal(slot), sql.Literal(LOG_CHUNK), opts))
                        while rows := await cur.fetchmany(BATCH):
                            for lsn, data in rows:
                                messages.append(parse_pgoutput(bytes(data)))
                                last = lsn
                except psycopg.errors.ObjectNotInPrerequisiteState as e:   # slot invalidated
                    raise Resync(str(e)) from None
            if not messages:
                return
            yield messages, last

    async def advance(self, slot: str, lsn) -> None:
        async with self.session() as conn:
            await conn.execute("SELECT pg_replication_slot_advance(%s, %s)", (slot, lsn))
            await conn.commit()


class MySource:
    engine = "mysql"

    def __init__(self, db: dbconnect.MySQL):
        self.db, self.spec = db, db.spec

    def _conn(self):
        import pymysql
        conn = self.db._connect()
        with conn.cursor() as cur:
            for stmt in (f"SET SESSION max_execution_time = {READ_TIMEOUT_MS}",
                         f"SET SESSION max_statement_time = {READ_TIMEOUT_MS / 1000}"):
                with contextlib.suppress(pymysql.err.MySQLError):
                    cur.execute(stmt)
        return conn

    async def describe(self, table: str) -> Described:
        def run():
            conn = self._conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT COLUMN_NAME FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = %s "
                                "AND TABLE_NAME = %s AND INDEX_NAME = 'PRIMARY' ORDER BY SEQ_IN_INDEX",
                                (self.spec.database, table))
                    return Described([r[0] for r in cur.fetchall()])
            finally:
                conn.close()
        return await asyncio.to_thread(run)

    def batches(self, t: Table, columns: list[dict], where: tuple | None = None) -> AsyncIterator[list]:
        import pymysql
        q = lambda n: "`" + n.replace("`", "``") + "`"
        query = f"SELECT {', '.join(q(c['remote']) for c in columns)} FROM {q(self.spec.database)}.{q(t.source)}"
        params: tuple = ()
        if where and where[0] == "cursor":
            query += f" WHERE {q(where[1])} >= %s"
            params = (where[2],)

        def produce(emit):
            conn = self._conn()
            try:
                with conn.cursor(pymysql.cursors.SSCursor) as cur:
                    cur.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
                    cur.execute(query, params)
                    while rows := cur.fetchmany(BATCH):
                        emit(rows)
            finally:
                with contextlib.suppress(Exception):
                    conn.rollback()
                conn.close()
        return _threaded(produce)


class MongoSource:
    engine = "mongodb"

    def __init__(self, db: dbconnect.Mongo):
        self.db, self.spec = db, db.spec

    async def describe(self, table: str) -> Described:
        return Described(["_id"])

    def batches(self, t: Table, columns: list[dict], where: tuple | None = None) -> AsyncIterator[list]:
        paths = [c.get("path") or c["remote"] for c in columns]
        flt = {where[1]: {"$gte": where[2]}} if where and where[0] == "cursor" else {}
        projection = {p: 1 for p in paths if p != "_id"} or {"_id": 1}

        def produce(emit):
            with self.db.connect() as db:
                rows = []
                for doc in db[t.source].find(flt, projection, batch_size=BATCH, max_time_ms=READ_TIMEOUT_MS):
                    rows.append([_path(doc, p) for p in paths])
                    if len(rows) >= BATCH:
                        emit(rows)
                        rows = []
                if rows:
                    emit(rows)
        return _threaded(produce)

    async def streams_supported(self, table: str) -> bool:
        from pymongo.errors import OperationFailure

        def run():
            with self.db.connect() as db:
                try:
                    with db[table].watch(max_await_time_ms=1) as s:
                        s.try_next()
                    return True
                except OperationFailure as e:
                    if e.code in (40573, 136):      # not a replica set / change streams not supported
                        return False
                    raise
        return await asyncio.to_thread(run)

    async def stream_start(self, table: str) -> dict:
        def run():
            with self.db.connect() as db, db[table].watch(max_await_time_ms=1) as s:
                s.try_next()
                return s.resume_token
        return {"token": await asyncio.to_thread(run)}

    def stream(self, t: Table) -> AsyncIterator[tuple[list[dict], dict]]:
        """Change events since the saved token, in batches, each with the token to save after it."""
        from pymongo.errors import OperationFailure

        def produce(emit):
            with self.db.connect() as db:
                try:
                    with db[t.source].watch(full_document="updateLookup", resume_after=t.state.get("token"),
                                            max_await_time_ms=500, batch_size=1000) as s:
                        events = []
                        while (ev := s.try_next()) is not None:
                            events.append(ev)
                            if ev["operationType"] in ("drop", "rename", "dropDatabase", "invalidate"):
                                break
                            if len(events) >= BATCH:
                                emit((events, s.resume_token))
                                events = []
                        emit((events, s.resume_token))
                except OperationFailure as e:
                    if e.code in (280, 286) or "resume" in str(e).lower():    # history no longer available
                        raise Resync("the change history has moved past pamoq's position") from None
                    raise
        return _threaded(produce)


def source_for(db) -> PgSource | MySource | MongoSource:
    return {"postgres": PgSource, "mysql": MySource, "mongodb": MongoSource}[db.spec.engine](db)


# --- PostgreSQL change feed (pgoutput, protocol 1) --------------------------------------------

def parse_pgoutput(buf: bytes) -> tuple:
    """One logical replication message → a small tuple. Unchanged large values (TOAST) come back
    as Ellipsis so they're left as they are."""
    kind, p = buf[0:1], 1

    def i32():
        nonlocal p
        v = struct.unpack_from(">i", buf, p)[0]
        p += 4
        return v

    def i16():
        nonlocal p
        v = struct.unpack_from(">h", buf, p)[0]
        p += 2
        return v

    def text():
        nonlocal p
        end = buf.index(b"\0", p)
        v = buf[p:end].decode()
        p = end + 1
        return v

    def tup():
        nonlocal p
        out: list = []
        for _ in range(i16()):
            k = buf[p:p + 1]
            p += 1
            if k == b"t":
                n = i32()
                out.append(buf[p:p + n].decode())
                p += n
            elif k == b"n":
                out.append(None)
            else:
                out.append(...)
        return out

    if kind == b"R":
        rel, ns, name = i32(), text(), text()
        p += 1                                   # replica identity setting
        cols = []
        for _ in range(i16()):
            p += 1                               # flags
            cols.append(text())
            p += 8                               # type oid, type modifier
        return ("relation", rel, ns, name, cols)
    if kind == b"I":
        rel = i32()
        p += 1
        return ("insert", rel, tup())
    if kind == b"U":
        rel, old = i32(), None
        if buf[p:p + 1] in (b"K", b"O"):
            p += 1
            old = tup()
        p += 1
        return ("update", rel, old, tup())
    if kind == b"D":
        rel = i32()
        p += 1
        return ("delete", rel, tup())
    if kind == b"T":
        n = i32()
        p += 1
        return ("truncate", [i32() for _ in range(n)])
    return (kind.decode(errors="replace"),)


# --- Warehouse side ---------------------------------------------------------------------------

class Warehouse:
    """Writes into the workspace schema as its loader role, so tables get the workspace's normal
    privileges and nothing outside the schema can be touched."""

    def __init__(self, dsn: str, schema: str, role: str, scratch: str):
        self.dsn, self.schema, self.role = dsn, schema, role
        self.scratch = scratch     # prefix for working tables; the warehouse allows no TEMP tables
        self.conn: psycopg.AsyncConnection | None = None

    def staging(self, what: str) -> str:
        """A working table in the workspace schema, created and dropped inside one transaction (so
        it never outlives it, even if the sync is interrupted)."""
        return f"{self.scratch}{what}_{pysecrets.token_hex(4)}"

    async def __aenter__(self):
        self.conn = await psycopg.AsyncConnection.connect(self.dsn, autocommit=True)
        return self

    async def __aexit__(self, *exc):
        await self.conn.close()

    @contextlib.asynccontextmanager
    async def tx(self):
        async with self.conn.transaction():
            await self.conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(self.role)))
            yield self.conn

    def name(self, table: str) -> sql.Composable:
        return sql.Identifier(self.schema, table)

    async def create(self, table: str, t: Table) -> None:
        defs = [sql.SQL("{} {}").format(sql.Identifier(c["name"]), sql.SQL(SQL_TYPES[c["type"]]))
                for c in t.columns]
        if t.keys:
            defs.append(sql.SQL("CONSTRAINT {} PRIMARY KEY ({})").format(
                sql.Identifier(f"pk_{pysecrets.token_hex(6)}"),
                sql.SQL(", ").join(sql.Identifier(n) for n in t.key_names)))
        async with self.tx() as c:
            await c.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(self.name(table)))
            await c.execute(sql.SQL("CREATE TABLE {} ({})").format(self.name(table), sql.SQL(", ").join(defs)))

    async def append(self, table: str, t: Table, rows: list[tuple]) -> None:
        cols = sql.SQL(", ").join(sql.Identifier(c["name"]) for c in t.columns)
        async with self.tx() as c, c.cursor().copy(
                sql.SQL("COPY {} ({}) FROM STDIN").format(self.name(table), cols)) as cp:
            for r in rows:
                await cp.write_row(r)

    async def swap(self, new: str, target: str) -> None:
        async with self.tx() as c:
            await c.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(self.name(target)))
            await c.execute(sql.SQL("ALTER TABLE {} RENAME TO {}").format(self.name(new), sql.Identifier(target)))

    async def drop(self, table: str) -> None:
        async with self.tx() as c:
            await c.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(self.name(table)))

    async def _staged(self, c, columns: list[dict], rows: list[tuple]) -> sql.Composable:
        name = self.name(self.staging("in"))
        await c.execute(sql.SQL("CREATE UNLOGGED TABLE {} ({})").format(name, sql.SQL(", ").join(
            sql.SQL("{} {}").format(sql.Identifier(col["name"]), sql.SQL(SQL_TYPES[col["type"]])) for col in columns)))
        names = sql.SQL(", ").join(sql.Identifier(col["name"]) for col in columns)
        async with c.cursor().copy(sql.SQL("COPY {} ({}) FROM STDIN").format(name, names)) as cp:
            for r in rows:
                await cp.write_row(r)
        return name

    async def upsert(self, t: Table, rows: list[tuple]) -> None:
        if not rows:
            return
        keys = sql.SQL(", ").join(sql.Identifier(k) for k in t.key_names)
        cols = sql.SQL(", ").join(sql.Identifier(c["name"]) for c in t.columns)
        rest = [c["name"] for c in t.columns if c["name"] not in t.key_names]
        action = sql.SQL("DO UPDATE SET {}").format(sql.SQL(", ").join(
            sql.SQL("{0} = EXCLUDED.{0}").format(sql.Identifier(n)) for n in rest)) if rest else sql.SQL("DO NOTHING")
        async with self.tx() as c:
            staged = await self._staged(c, t.columns, rows)
            await c.execute(sql.SQL("INSERT INTO {} ({}) SELECT DISTINCT ON ({}) {} FROM {} "
                                    "ON CONFLICT ({}) {}").format(self.name(t.target), cols, keys, cols, staged, keys, action))
            await c.execute(sql.SQL("DROP TABLE {}").format(staged))

    async def update_some(self, t: Table, key: tuple, values: dict[str, Any]) -> None:
        """An update whose large unchanged values weren't sent: set only the columns that were."""
        if not values:
            return
        sets = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(n)) for n in values)
        match = sql.SQL(" AND ").join(sql.SQL("{} = %s").format(sql.Identifier(n)) for n in t.key_names)
        async with self.tx() as c:
            await c.execute(sql.SQL("UPDATE {} SET {} WHERE {}").format(self.name(t.target), sets, match),
                            (*values.values(), *key))

    async def delete(self, t: Table, keys: list[tuple]) -> None:
        if not keys:
            return
        key_cols = [c for c in t.columns if c["remote"] in t.keys]
        key_cols.sort(key=lambda c: t.keys.index(c["remote"]))
        match = sql.SQL(" AND ").join(sql.SQL("t.{0} = d.{0}").format(sql.Identifier(c["name"])) for c in key_cols)
        async with self.tx() as c:
            staged = await self._staged(c, key_cols, keys)
            await c.execute(sql.SQL("DELETE FROM {} t USING {} d WHERE {}").format(self.name(t.target), staged, match))
            await c.execute(sql.SQL("DROP TABLE {}").format(staged))

    async def size(self, table: str) -> tuple[int, int]:
        row = await (await self.conn.execute(sql.SQL(
            "SELECT (SELECT count(*) FROM {}), pg_total_relation_size({})").format(
                self.name(table), sql.Literal(f'"{self.schema}"."{table}"')))).fetchone()
        return int(row[0]), int(row[1])

    async def drop_scratch(self, prefix: str) -> None:
        """Tables left half-built by an interrupted sync."""
        rows = await (await self.conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = %s AND starts_with(tablename, %s)",
            (self.schema, prefix))).fetchall()
        for (name,) in rows:
            await self.drop(name)

    async def bytes_of(self, table: str) -> int:
        row = await (await self.conn.execute("SELECT pg_total_relation_size(to_regclass(%s))",
                                             (f'"{self.schema}"."{table}"',))).fetchone()
        return int(row[0] or 0)


# --- Applying changes -------------------------------------------------------------------------

class Pending:
    """Changes for one table, collapsed per primary key so the last change wins and applying them
    is order-independent across keys."""

    def __init__(self, t: Table):
        self.t, self.by_key, self.count = t, {}, 0

    def put(self, row: tuple) -> None:
        key = tuple(row[self.t.index(k)] for k in self.t.keys)
        self.by_key[key] = ("row", row)
        self.count += 1

    def put_partial(self, key: tuple, values: dict[str, Any]) -> None:
        prev = self.by_key.get(key)
        if prev and prev[0] == "row":
            row = list(prev[1])
            for name, v in values.items():
                row[next(i for i, c in enumerate(self.t.columns) if c["name"] == name)] = v
            self.by_key[key] = ("row", tuple(row))
        elif prev and prev[0] == "part":
            self.by_key[key] = ("part", {**prev[1], **values})
        elif not prev:
            self.by_key[key] = ("part", values)
        self.count += 1

    def delete(self, key: tuple) -> None:
        self.by_key[key] = ("del", None)
        self.count += 1

    async def flush(self, wh: Warehouse) -> int:
        if not self.by_key:
            return 0
        rows = [v for kind, v in self.by_key.values() if kind == "row"]
        dels = [k for k, (kind, _) in self.by_key.items() if kind == "del"]
        await wh.delete(self.t, dels)
        await wh.upsert(self.t, rows)
        for k, (kind, v) in self.by_key.items():
            if kind == "part":
                await wh.update_some(self.t, k, v)
        n = len(self.by_key)
        self.by_key, self.count = {}, 0
        return n


# --- The sync ---------------------------------------------------------------------------------

@dataclass
class Limits:
    max_rows: int
    max_bytes: int
    used_elsewhere: int        # bytes other replicas in the workspace already use


def slot_name(connection_id) -> str:
    return "pamoq_" + str(connection_id).replace("-", "")[:24]


def target_columns(engine: str, info: TableInfo, stored: list[dict]) -> list[dict]:
    cols = [{k: c[k] for k in ("name", "type", "remote", "path") if k in c} for c in info.columns]
    if engine != "mongodb":
        return cols
    # MongoDB fields come from a sample, which varies a little: keep what the copy already has and
    # only add fields not seen before, so a rare field doesn't trigger a fresh copy every sync
    keyed = [{"name": KEY_COLUMN, "type": "text", "remote": "_id", "path": "_id"}]
    if stored:
        have = {c["remote"] for c in stored}
        taken = {c["name"] for c in stored}
        extra = []
        for c in cols:
            if c["remote"] not in have:
                extra.append({**c, "name": safe_identifier(c["name"], taken)})
        return stored + extra[:max(0, dbconnect.MAX_FIELDS + 1 - len(stored))]
    return keyed + [c for c in cols if c["name"] != KEY_COLUMN]


async def plan(src, info: TableInfo, t: Table, *, change_log: bool, logged: set[str],
               streams: bool) -> None:
    described = await src.describe(info.name)
    remotes = {c["remote"] for c in t.columns}
    t.keys = described.keys if described.keys and all(k in remotes for k in described.keys) else []
    changed_at = next((c["remote"] for c in t.columns if c["type"] == "timestamp"
                       and "." not in c["remote"] and CHANGED_AT.match(c["remote"])), None)
    if not t.keys:
        method, cursor = "full", None
    elif src.engine == "mongodb" and streams or src.engine == "postgres" and change_log and info.name in logged:
        method, cursor = "change_log", None
    elif changed_at:
        method, cursor = "changes", changed_at
    elif src.engine == "postgres" and described.xmin:
        method, cursor = "changes", "xmin"
    else:
        method, cursor = "full", None
    if (method, cursor) != (t.method, t.cursor) or [(c["remote"], c["type"]) for c in t.columns] != \
            [(c["remote"], c["type"]) for c in t.stored_columns]:
        t.resync = True
    t.method, t.cursor = method, cursor


class Run:
    """One sync of one replica connection."""

    def __init__(self, src, wh: Warehouse, limits: Limits, slot: str, publication: str, scratch: str):
        self.src, self.wh, self.limits = src, wh, limits
        self.scratch = scratch                 # name prefix for tables being built (dropped with the connection)
        self.slot, self.publication = slot, publication
        self.notes: list[str] = []

    async def copy(self, t: Table) -> None:
        """A fresh copy of the whole table, swapped in when complete."""
        new = f"{self.scratch}{pysecrets.token_hex(5)}"
        if t.method == "change_log" and self.src.engine == "mongodb":
            t.state = await self.src.stream_start(t.source)          # changes after this point are replayed
        elif t.cursor == "xmin":
            t.state = {"xmin": await self.src.snapshot_xmin()}
        else:
            t.state = {}
        await self.wh.create(new, t)
        rows, latest = 0, None
        cursor_at = t.index(t.cursor) if t.cursor and t.cursor != "xmin" else None
        try:
            async for batch in self.src.batches(t, t.columns):
                coerced = [row_of(t, list(r)) for r in batch]
                if cursor_at is not None:
                    seen = [r[cursor_at] for r in batch if r[cursor_at] is not None]
                    if seen:
                        latest = max([latest, *seen]) if latest is not None else max(seen)
                await self.wh.append(new, t, coerced)
                rows += len(coerced)
                if rows > self.limits.max_rows:
                    raise ReplicaError(f"{t.source} has more than {self.limits.max_rows:,} rows, the most a replica "
                                       "keeps per table. Read it live instead, or leave it out.")
                if rows % (BATCH * 20) == 0:
                    await self._check_size(t, new)
            await self._check_size(t, new)
            await self.wh.swap(new, t.target)
        except BaseException:
            await self.wh.drop(new)
            raise
        if latest is not None:
            t.state = {"cursor": _jsonable(latest)}
        now = dt.datetime.now(dt.UTC)
        t.copied_at, t.keys_checked_at, t.resync = now, now, False
        t.stored_columns = t.columns

    async def _check_size(self, t: Table, table: str) -> None:
        used = self.limits.used_elsewhere + await self.wh.bytes_of(table)
        if used > self.limits.max_bytes:
            raise ReplicaError(
                f"Copying {t.source} would take the workspace's replicas past their "
                f"{self.limits.max_bytes // 2**20:,} MB limit. Leave out large tables (read them live instead) "
                "or remove other replicas.")

    async def changed_rows(self, t: Table) -> int:
        """Rows changed since the last sync, plus a 10-minute overlap for late commits."""
        p = Pending(t)
        applied = 0
        if t.cursor == "xmin":
            since = t.state.get("xmin")
            now_xmin = await self.src.snapshot_xmin()
            if since is None or now_xmin // 2**32 != since // 2**32:      # transaction ids wrapped around
                raise Resync("row versions wrapped around")
            where: tuple = ("xmin", since)
        else:
            since = _from_json(t.state.get("cursor"))
            if since is None:
                raise Resync("no position saved yet")
            where = ("cursor", t.cursor, since - OVERLAP)
        latest = since
        cursor_at = t.index(t.cursor) if t.cursor != "xmin" else None
        async for batch in self.src.batches(t, t.columns, where):
            for r in batch:
                p.put(row_of(t, list(r)))
                if cursor_at is not None and r[cursor_at] is not None and r[cursor_at] > latest:
                    latest = r[cursor_at]
            if p.count >= BATCH:
                applied += await p.flush(self.wh)
        applied += await p.flush(self.wh)
        t.state = {"xmin": now_xmin} if t.cursor == "xmin" else {"cursor": _jsonable(latest)}
        return applied

    async def remove_deleted(self, t: Table) -> int:
        """Deletes rows whose keys are gone from the source: their keys are streamed into a
        temporary table here and compared, so memory stays flat however big the table is."""
        key_cols = sorted((c for c in t.columns if c["remote"] in t.keys), key=lambda c: t.keys.index(c["remote"]))
        key_t = Table(t.source, t.target, key_cols, t.keys)
        names = sql.SQL(", ").join(sql.Identifier(c["name"]) for c in key_cols)
        match = sql.SQL(" AND ").join(sql.SQL("t.{0} = k.{0}").format(sql.Identifier(c["name"])) for c in key_cols)
        staged = self.wh.name(self.wh.staging("keys"))
        async with self.wh.tx() as c:
            await c.execute(sql.SQL("CREATE UNLOGGED TABLE {} ({})").format(staged, sql.SQL(", ").join(
                sql.SQL("{} {}").format(sql.Identifier(col["name"]), sql.SQL(SQL_TYPES[col["type"]])) for col in key_cols)))
            async for batch in self.src.batches(key_t, key_cols):
                async with c.cursor().copy(sql.SQL("COPY {} ({}) FROM STDIN").format(staged, names)) as cp:
                    for r in batch:
                        await cp.write_row(row_of(key_t, list(r)))
            await c.execute(sql.SQL("ANALYZE {}").format(staged))
            cur = await c.execute(sql.SQL("DELETE FROM {} t WHERE NOT EXISTS (SELECT 1 FROM {} k WHERE {})")
                                  .format(self.wh.name(t.target), staged, match))
            gone = cur.rowcount
            await c.execute(sql.SQL("DROP TABLE {}").format(staged))
        t.keys_checked_at = dt.datetime.now(dt.UTC)
        return gone

    async def mongo_stream(self, t: Table) -> int:
        p, applied = Pending(t), 0
        async for events, token in self.src.stream(t):
            for ev in events:
                op = ev["operationType"]
                if op in ("drop", "rename", "dropDatabase", "invalidate"):
                    raise Resync(f"the collection was {op}ped")
                if op == "delete":
                    p.delete((coerce(ev["documentKey"]["_id"], "text"),))
                elif op in ("insert", "update", "replace") and ev.get("fullDocument") is not None:
                    doc = ev["fullDocument"]
                    p.put(row_of(t, [_path(doc, c.get("path") or c["remote"]) for c in t.columns]))
            applied += await p.flush(self.wh)
            t.state = {"token": token}
        return applied

    async def pg_log(self, tables: list[Table]) -> int:
        """Applies the PostgreSQL change feed to every table kept by it, then moves the slot."""
        by_name = {t.source: t for t in tables}
        pending = {t.source: Pending(t) for t in tables}
        relations: dict[int, tuple[Table | None, list[str]]] = {}
        applied = 0
        schema = self.src.spec.schema_name

        def values(t: Table, cols: list[str], tup: list) -> tuple[list, dict]:
            pos = {name: i for i, name in enumerate(cols)}
            full, given = [], {}
            for c in t.columns:
                v = tup[pos[c["remote"]]] if c["remote"] in pos else None
                full.append(v)
                if v is not ...:
                    given[c["name"]] = coerce(v, c["type"])
            return full, given

        def key_of(t: Table, cols: list[str], tup: list) -> tuple:
            pos = {name: i for i, name in enumerate(cols)}
            return tuple(coerce(tup[pos[k]], next(c["type"] for c in t.columns if c["remote"] == k)) for k in t.keys)

        async for messages, lsn in self.src.log_chunks(self.slot, self.publication):
            for m in messages:
                kind = m[0]
                if kind == "relation":
                    _, rel, ns, name, cols = m
                    t = by_name.get(name) if ns == schema else None
                    if t and not t.resync and not {c["remote"] for c in t.columns} <= set(cols):
                        t.resync = True                       # a column was dropped or renamed
                    relations[rel] = (t, cols)
                    continue
                if kind == "truncate":
                    for rel in m[1]:
                        t = relations.get(rel, (None, []))[0]
                        if t:
                            t.resync = True
                    continue
                if kind not in ("insert", "update", "delete"):
                    continue
                t, cols = relations.get(m[1], (None, []))
                if t is None or t.resync:
                    continue
                p = pending[t.source]
                if kind == "insert":
                    full, _ = values(t, cols, m[2])
                    p.put(row_of(t, full))
                elif kind == "update":
                    old, new = m[2], m[3]
                    if old is not None:
                        old_key = key_of(t, cols, old)
                        if old_key != key_of(t, cols, new):
                            p.delete(old_key)
                    full, given = values(t, cols, new)
                    if any(v is ... for v in full):
                        p.put_partial(key_of(t, cols, new), given)
                    else:
                        p.put(row_of(t, full))
                else:
                    p.delete(key_of(t, cols, m[2]))
                if p.count >= BATCH:
                    applied += await p.flush(self.wh)
            for p in pending.values():
                applied += await p.flush(self.wh)
            await self.src.advance(self.slot, lsn)       # only now: the changes are stored
        return applied


def _jsonable(v):
    if isinstance(v, dt.datetime):
        return {"t": "dt", "v": v.isoformat()}
    if isinstance(v, dt.date):
        return {"t": "d", "v": v.isoformat()}
    if isinstance(v, (int, float, str)):
        return {"t": "raw", "v": v}
    return {"t": "raw", "v": str(v)}


def _from_json(v):
    if not v:
        return None
    if v["t"] == "dt":
        return dt.datetime.fromisoformat(v["v"])
    if v["t"] == "d":
        return dt.date.fromisoformat(v["v"])
    return v["v"]


# --- State in the app database ----------------------------------------------------------------

async def load_tables(conn, connection_id) -> dict[str, dict]:
    rows = await (await conn.execute("SELECT * FROM replica_tables WHERE connection_id = %s",
                                     (connection_id,))).fetchall()
    return {r["source"]: r for r in rows}


async def save_table(conn, connection_id, t: Table) -> None:
    await conn.execute(
        "INSERT INTO replica_tables (connection_id, source, target, method, keys, cursor_column, state, columns, "
        "row_count, bytes, copied_at, keys_checked_at, synced_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now()) "
        "ON CONFLICT (connection_id, source) DO UPDATE SET target = EXCLUDED.target, method = EXCLUDED.method, "
        "keys = EXCLUDED.keys, cursor_column = EXCLUDED.cursor_column, state = EXCLUDED.state, "
        "columns = EXCLUDED.columns, row_count = EXCLUDED.row_count, bytes = EXCLUDED.bytes, "
        "copied_at = EXCLUDED.copied_at, keys_checked_at = EXCLUDED.keys_checked_at, synced_at = now()",
        (connection_id, t.source, t.target, t.method, Jsonb(t.keys), t.cursor, Jsonb(t.state),
         Jsonb(t.stored_columns), t.row_count, t.bytes, t.copied_at, t.keys_checked_at))


async def workspace_bytes(conn, tenant_id, exclude_connection=None) -> int:
    row = await (await conn.execute(
        "SELECT COALESCE(SUM(r.bytes), 0) AS n FROM replica_tables r JOIN connections c ON c.id = r.connection_id "
        "WHERE c.tenant_id = %s AND c.id IS DISTINCT FROM %s", (tenant_id, exclude_connection))).fetchone()
    return int(row["n"])


def summary_text(tables: list[Table]) -> str:
    """'Kept in sync: 2 tables from the change log, 1 by changed rows.' for the connection page."""
    counts: dict[str, int] = {}
    for t in tables:
        counts[t.method] = counts.get(t.method, 0) + 1
    parts = [f"{n} by {METHODS[m]}" for m, n in sorted(counts.items(), key=lambda kv: -kv[1])]
    size = sum(t.bytes or 0 for t in tables)
    rows = sum(t.row_count or 0 for t in tables)
    return (f"Replica of {len(tables)} table{'s' if len(tables) != 1 else ''} ({rows:,} rows, "
            f"{_mb(size)}), kept in sync: " + ", ".join(parts) + ".")


def _mb(n: int) -> str:
    return f"{n / 2**20:.1f} MB" if n < 2**30 else f"{n / 2**30:.2f} GB"


__all__ = ["DbError", "Limits", "ReplicaError", "Resync", "Run", "Table", "Warehouse", "coerce",
           "load_tables", "parse_pgoutput", "plan", "save_table", "slot_name", "source_for",
           "summary_text", "target_columns", "workspace_bytes"]
