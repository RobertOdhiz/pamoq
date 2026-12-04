import asyncio
import json
import os
import secrets
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar
from urllib.parse import parse_qs, urlparse

import psycopg
import pytest

from pamoq import connectors, netguard, tenants
from pamoq.connectors import ConnectorError
from pamoq.payments import Flutterwave, Paystack

KEY = "sk_test_" + "a1" * 16
WAREHOUSE = os.environ.get("TEST_WAREHOUSE_URL")


def test_keys_are_checked_before_anything_is_sent():
    p = Paystack()
    assert p.headers({"secret_key": KEY})["Authorization"] == f"Bearer {KEY}"
    with pytest.raises(ConnectorError, match="public key"):
        p.headers({"secret_key": "pk_live_" + "x" * 30})
    with pytest.raises(ConnectorError, match="sk_live_"):
        p.headers({"secret_key": "nonsense"})
    with pytest.raises(ConnectorError, match="public key"):
        Flutterwave().headers({"secret_key": "FLWPUBK-abc"})
    assert Flutterwave().check_key("FLWSECK_TEST-" + "b" * 32 + "-X")


def test_choices_and_defaults():
    p = Paystack()
    assert [r.slug for r in p.chosen({})] == ["transactions", "customers", "refunds"]
    assert [r.slug for r in p.chosen({"resources": ["settlements"]})] == ["settlements"]
    split = connectors.split_fields(p, {"secret_key": KEY, "resources": ["transactions", "bogus"]})
    assert split.config == {"resources": ["transactions"]} and split.secrets == {"secret_key": KEY}


def test_since_parameter_has_an_overlap():
    assert Paystack().since_param("2026-03-10T08:00:00Z") == {"from": "2026-03-08T08:00:00.000Z"}
    assert Flutterwave().since_param("2026-03-10T08:00:00Z") == {"from": "2026-03-08"}
    assert Paystack().since_param(None) == {}


class FakePaystack(BaseHTTPRequestHandler):
    """Paystack's shape: {"status", "data": [...], "meta": {"total", "page", "pageCount", "perPage"}}."""

    tx: ClassVar[list] = []
    seen: ClassVar[list] = []

    def do_GET(self):
        url = urlparse(self.path)
        qs = parse_qs(url.query)
        FakePaystack.seen.append((self.command, url.path, qs, self.headers.get("Authorization")))
        rows = {"/transaction": self.tx, "/customer": [{"id": 1, "email": "a@b.ke", "createdAt": "2026-01-01T00:00:00.000Z"}],
                "/refund": []}[url.path]
        if "from" in qs:
            rows = [r for r in rows if r["createdAt"] >= qs["from"][0]]
        per, page = int(qs.get("perPage", ["50"])[0]), int(qs.get("page", ["1"])[0])
        body = json.dumps({"status": True, "data": rows[(page - 1) * per: page * per],
                           "meta": {"total": len(rows), "page": page, "perPage": per,
                                    "pageCount": max(1, -(-len(rows) // per))}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.mark.skipif(not WAREHOUSE, reason="set TEST_WAREHOUSE_URL to run against dev Postgres")
def test_paystack_sync_pages_converts_amounts_and_merges(tmp_path, monkeypatch):
    FakePaystack.tx = [{"id": i, "amount": 150000 + i, "fees": 2250, "currency": "KES", "status": "success",
                        "createdAt": f"2026-01-{i % 28 + 1:02d}T10:00:00.000Z"} for i in range(1, 251)]
    FakePaystack.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakePaystack)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(netguard, "_resolve", lambda host: ["93.184.215.14"])
    monkeypatch.setattr(Paystack, "BASE", f"http://127.0.0.1:{server.server_port}")
    slug = f"t_test{uuid.uuid4().hex[:8]}"
    dbname = psycopg.conninfo.conninfo_to_dict(WAREHOUSE)["dbname"]

    async def admin(fn):
        async with await psycopg.AsyncConnection.connect(WAREHOUSE, autocommit=True) as conn:
            await fn(conn, slug)

    asyncio.run(admin(lambda c, s: tenants.create_warehouse_space(c, s, secrets.token_urlsafe(12), dbname)))
    try:
        ctx = connectors.SyncContext(schema=slug, loader_role=tenants.loader_role(slug), warehouse_dsn=WAREHOUSE,
                                     pipelines_dir=str(tmp_path), table_prefix="shop", connection_id=str(uuid.uuid4()))
        synced = asyncio.run(Paystack().sync(ctx, {"_name": "Shop"}, {"secret_key": KEY}))
        assert sorted(t.table for t in synced) == ["shop_customers", "shop_transactions"]   # refunds: empty
        assert all(m == "GET" and auth == f"Bearer {KEY}" for m, _, _, auth in FakePaystack.seen)
        assert len([s for s in FakePaystack.seen if s[1] == "/transaction"]) == 3              # 250 rows, 100 a page
        with psycopg.connect(WAREHOUSE) as conn:
            n, amount = conn.execute(f"SELECT count(*), max(amount) FROM {slug}.shop_transactions").fetchone()
        assert n == 250 and float(amount) == 1502.50                                             # kobo → shillings

        # A payment changes status and a new one arrives: the next sync asks only for recent records
        FakePaystack.tx[249] = {**FakePaystack.tx[249], "status": "reversed"}
        FakePaystack.tx.append({"id": 999, "amount": 500, "fees": 0, "currency": "KES", "status": "success",
                                "createdAt": "2026-01-28T12:00:00.000Z"})
        FakePaystack.seen = []
        asyncio.run(Paystack().sync(ctx, {"_name": "Shop"}, {"secret_key": KEY}))
        sent = [qs for _, path, qs, _ in FakePaystack.seen if path == "/transaction"]
        assert sent[0]["from"] == ["2026-01-26T10:00:00.000Z"]       # newest at the last sync, minus 2 days
        with psycopg.connect(WAREHOUSE) as conn:
            n = conn.execute(f"SELECT count(*) FROM {slug}.shop_transactions").fetchone()[0]
            status = conn.execute(f"SELECT status FROM {slug}.shop_transactions WHERE id = 250").fetchone()[0]
        assert n == 251 and status == "reversed"
    finally:
        server.shutdown()
        asyncio.run(admin(tenants.drop_warehouse_space))
