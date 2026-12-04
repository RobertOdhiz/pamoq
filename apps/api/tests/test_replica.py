import asyncio
import datetime as dt
import decimal
import struct

import pytest
from fastapi import HTTPException

from pamoq import replica, schedule
from pamoq.dbconnect import DbSpec, TableInfo, split
from pamoq.replica import Pending, ReplicaError, Run, Table, coerce, parse_pgoutput
from pamoq.routes.connections import check_schedule

# --- values -------------------------------------------------------------------------------------


@pytest.mark.parametrize("value,typ,expected", [
    ("42", "integer", 42), (42.0, "integer", 42), (42.5, "integer", None), (True, "integer", 1),
    ("$1,234.50", "decimal", decimal.Decimal("1234.50")), ("nan", "decimal", None), (True, "decimal", None),
    ("t", "boolean", True), ("no", "boolean", False), (b"\x01", "boolean", True), ("maybe", "boolean", None),
    ("2025-03-04", "date", dt.date(2025, 3, 4)), (dt.datetime(2025, 3, 4, 10), "date", dt.date(2025, 3, 4)),
    ("2025-03-04 10:00:00+03", "timestamp", dt.datetime(2025, 3, 4, 7)),          # change-log text, to UTC
    (dt.datetime(2025, 3, 4, 10, tzinfo=dt.timezone(dt.timedelta(hours=3))), "timestamp", dt.datetime(2025, 3, 4, 7)),
    ("not a date", "timestamp", None), ({"a": 1}, "text", '{"a": 1}'), (b"blob", "text", None), (None, "text", None),
])
def test_coerce(value, typ, expected):
    assert coerce(value, typ) == expected


def test_driver_and_change_log_values_agree():
    """The first copy reads driver objects, the change log reads text: both must store the same."""
    pairs = [(dt.datetime(2025, 1, 1, 12, tzinfo=dt.UTC), "2025-01-01 12:00:00+00", "timestamp"),
             (decimal.Decimal("10.50"), "10.50", "decimal"), (True, "t", "boolean"), (7, "7", "integer"),
             (dt.date(2025, 1, 2), "2025-01-02", "date")]
    for obj, text, typ in pairs:
        assert coerce(obj, typ) == coerce(text, typ)


# --- PostgreSQL change feed ------------------------------------------------------------------------

def _s(t: str) -> bytes:
    return t.encode() + b"\0"


def _tuple(values) -> bytes:
    out = struct.pack(">h", len(values))
    for v in values:
        if v is None:
            out += b"n"
        elif v is ...:
            out += b"u"
        else:
            out += b"t" + struct.pack(">i", len(v.encode())) + v.encode()
    return out


def test_parse_pgoutput_messages():
    rel = b"R" + struct.pack(">i", 16384) + _s("shop") + _s("orders") + b"d" + struct.pack(">h", 2) + \
        b"\x01" + _s("id") + struct.pack(">ii", 23, -1) + b"\x00" + _s("note") + struct.pack(">ii", 25, -1)
    assert parse_pgoutput(rel) == ("relation", 16384, "shop", "orders", ["id", "note"])
    assert parse_pgoutput(b"I" + struct.pack(">i", 16384) + b"N" + _tuple(["1", None])) == ("insert", 16384, ["1", None])
    upd = b"U" + struct.pack(">i", 16384) + b"K" + _tuple(["1", None]) + b"N" + _tuple(["2", ...])
    assert parse_pgoutput(upd) == ("update", 16384, ["1", None], ["2", ...])
    assert parse_pgoutput(b"D" + struct.pack(">i", 1) + b"K" + _tuple(["9"])) == ("delete", 1, ["9"])
    assert parse_pgoutput(b"T" + struct.pack(">i", 2) + b"\x00" + struct.pack(">ii", 5, 6)) == ("truncate", [5, 6])
    assert parse_pgoutput(b"B" + bytes(20)) == ("B",)


# --- collapsing changes ------------------------------------------------------------------------------

def _table(**kw) -> Table:
    cols = [{"name": "id", "type": "integer", "remote": "id"}, {"name": "note", "type": "text", "remote": "note"},
            {"name": "body", "type": "text", "remote": "body"}]
    return Table(source="orders", target="x_orders", columns=cols, keys=["id"], **kw)


def test_pending_keeps_the_last_change_per_key():
    p = Pending(_table())
    p.put((1, "a", "big"))
    p.put_partial((1,), {"note": "b"})          # an update that didn't resend the large body
    p.put((2, "x", "y"))
    p.delete((2,))
    p.delete((3,))
    p.put((3, "back", None))                    # deleted, then inserted again
    p.put_partial((4,), {"note": "only"})
    assert p.by_key == {(1,): ("row", (1, "b", "big")), (2,): ("del", None), (3,): ("row", (3, "back", None)),
                        (4,): ("part", {"note": "only"})}


class FakeWarehouse:
    def __init__(self):
        self.rows, self.created, self.dropped, self.swapped = {}, [], [], []

    async def create(self, name, t):
        self.created.append(name)

    async def append(self, name, t, rows):
        for r in rows:
            self.rows[r[0]] = r

    async def swap(self, new, target):
        self.swapped.append((new, target))

    async def drop(self, name):
        self.dropped.append(name)

    async def bytes_of(self, name):
        return len(self.rows) * 1000


class FakeSource:
    engine = "mysql"

    def __init__(self, rows):
        self.rows = rows

    async def batches(self, t, columns, where=None):
        for i in range(0, len(self.rows), 2):
            yield self.rows[i:i + 2]


def _run(rows, max_rows=100, max_bytes=10**9, used=0):
    wh = FakeWarehouse()
    return Run(FakeSource(rows), wh, replica.Limits(max_rows, max_bytes, used), "slot", "pub", "p_pamoq_new_"), wh


def test_copy_builds_aside_then_swaps_and_remembers_the_cursor():
    t = _table(method="changes", cursor="note")
    run, wh = _run([(1, "2025-01-01", ""), (2, "2025-03-01", ""), (3, "2025-02-01", "")])
    asyncio.run(run.copy(t))
    assert wh.swapped == [(wh.created[0], "x_orders")] and wh.created[0].startswith("p_pamoq_new_")
    assert t.state == {"cursor": {"t": "raw", "v": "2025-03-01"}} and not t.resync


def test_copy_stops_at_the_row_limit_and_cleans_up():
    run, wh = _run([(i, "n", "") for i in range(10)], max_rows=3)
    with pytest.raises(ReplicaError, match="more than 3 rows"):
        asyncio.run(run.copy(_table()))
    assert wh.dropped == wh.created and not wh.swapped


def test_copy_stops_at_the_workspace_size_limit():
    run, wh = _run([(i, "n", "") for i in range(4)], max_bytes=10_000, used=9_000)
    with pytest.raises(ReplicaError, match="MB limit"):
        asyncio.run(run.copy(_table()))
    assert not wh.swapped


# --- choosing how each table is kept in sync ---------------------------------------------------------

class Describes:
    def __init__(self, engine, keys, xmin=False):
        self.engine, self.keys, self.xmin = engine, keys, xmin

    async def describe(self, name):
        return replica.Described(self.keys, self.xmin)


def _plan(engine, columns, keys, *, xmin=False, change_log=False, logged=(), streams=False):
    info = TableInfo("orders", 10, columns)
    t = Table("orders", "x_orders", replica.target_columns(engine, info, []), [])
    asyncio.run(replica.plan(Describes(engine, keys, xmin), info, t, change_log=change_log,
                             logged=set(logged), streams=streams))
    return t.method, t.cursor


COLS = [{"name": "id", "type": "integer", "remote": "id"},
        {"name": "updated_at", "type": "timestamp", "remote": "updated_at"}]


def test_plan_prefers_the_lightest_way():
    assert _plan("postgres", COLS, ["id"], change_log=True, logged={"orders"}) == ("change_log", None)
    assert _plan("postgres", COLS, ["id"], change_log=True, logged=set()) == ("changes", "updated_at")
    assert _plan("postgres", COLS[:1], ["id"], xmin=True) == ("changes", "xmin")
    assert _plan("postgres", COLS[:1], ["id"], xmin=False) == ("full", None)       # a view
    assert _plan("mysql", COLS, ["id"]) == ("changes", "updated_at")
    assert _plan("mysql", COLS, []) == ("full", None)                               # no primary key
    assert _plan("mongodb", COLS[1:], ["_id"], streams=True) == ("change_log", None)
    assert _plan("mongodb", COLS[1:], ["_id"], streams=False) == ("changes", "updated_at")


@pytest.mark.parametrize("name,match", [("updated_at", True), ("updatedAt", True), ("last_modified", True),
                                        ("modified_on", True), ("created_at", False), ("update_count", False)])
def test_changed_at_names(name, match):
    assert bool(replica.CHANGED_AT.match(name)) is match


def test_mongo_columns_only_grow():
    """Fields come from a sample: a field missing from one sample mustn't trigger a fresh copy."""
    first = replica.target_columns("mongodb", TableInfo("o", 1, [{"name": "a", "type": "text", "remote": "a", "path": "a"}]), [])
    assert [c["name"] for c in first] == [replica.KEY_COLUMN, "a"]
    again = replica.target_columns("mongodb", TableInfo("o", 1, [{"name": "b", "type": "text", "remote": "b", "path": "b"}]), first)
    assert [c["remote"] for c in again] == ["_id", "a", "b"]


# --- settings ---------------------------------------------------------------------------------------

def test_copy_mode_is_now_called_replica():
    assert DbSpec.model_validate({"engine": "postgres", "host": "db.example.com", "database": "d", "user": "u",
                                  "mode": "copy"}).mode == "replica"


def test_publication_name_is_checked():
    base = {"engine": "postgres", "host": "db.example.com", "database": "d", "user": "u", "password": "p",
            "mode": "replica", "change_log": True}
    assert split({**base, "publication": "pamoq"})[0]["publication"] == "pamoq"
    with pytest.raises(ValueError, match="publication"):
        split({**base, "publication": "x; DROP"})


def test_minute_schedules_are_only_for_replicas():
    every = schedule.parse({"type": "interval", "hours": 1, "minutes": 15})
    assert schedule.describe(every) == "Every 15 minutes"
    now = dt.datetime(2025, 1, 1, tzinfo=dt.UTC)
    assert schedule.next_run(every, "UTC", now, last_sync=now) == now + dt.timedelta(minutes=15)
    check_schedule("database", {"mode": "replica"}, every)
    for kind, config in (("database", {"mode": "live"}), ("url", {})):
        with pytest.raises(HTTPException):
            check_schedule(kind, config, every)
    with pytest.raises(ValueError):
        schedule.parse({"type": "interval", "minutes": 1})


def test_summary_text():
    t1 = _table(method="change_log", row_count=10, bytes=2**20)
    t2 = _table(method="full", row_count=5, bytes=2**20)
    assert replica.summary_text([t1, t2]) == ("Replica of 2 tables (15 rows, 2.0 MB), kept in sync: "
                                              "1 by change log, 1 by full re-read.")
