import asyncio
import json
import os
import secrets
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar
from urllib.parse import parse_qs, urlparse

import jwt
import psycopg
import pytest
import respx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from pamoq import connectors, google, netguard, tenants
from pamoq.connectors import ConnectorError, GoogleSheets

SHEET = "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms"
SHEET_ID = "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms"

# --- Google Sheets: links -------------------------------------------------------------------------


@pytest.mark.parametrize("link,expected", [
    (f"{SHEET}/edit#gid=0", f"{SHEET}/export?format=csv&gid=0"),
    (f"{SHEET}/edit?gid=123#gid=123", f"{SHEET}/export?format=csv&gid=123"),
    (f"{SHEET}/edit", f"{SHEET}/export?format=csv&gid=0"),
])
def test_sheet_export_url(link, expected):
    assert GoogleSheets.export_url(link) == expected


def test_sheet_rejects_other_links():
    with pytest.raises(ConnectorError, match="Google Sheets link"):
        GoogleSheets.parse_link("https://example.com/sheet")


# --- Google Sheets: service accounts ----------------------------------------------------------------


def make_key(email="reader@proj.iam.gserviceaccount.com") -> dict:
    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()).decode()
    return {"type": "service_account", "project_id": "proj", "private_key_id": "k1",
            "private_key": pem, "client_email": email,
            "token_uri": "https://oauth2.googleapis.com/token"}


def test_key_file_validation():
    assert google.parse_key(json.dumps(make_key()))["client_email"].startswith("reader@")
    with pytest.raises(google.GoogleError, match="valid JSON"):
        google.parse_key("{nope")
    with pytest.raises(google.GoogleError, match="service-account key"):
        google.parse_key({"type": "authorized_user"})
    with pytest.raises(google.GoogleError, match="missing private_key"):
        google.parse_key({"type": "service_account", "client_email": "a", "token_uri": "b"})


@respx.mock
def test_private_sheet_read_through_service_account():
    google._tokens.clear()
    key = make_key()
    token = respx.post(key["token_uri"]).respond(json={"access_token": "ya29.t", "expires_in": 3600})
    respx.get(f"{google.SHEETS_API}/{SHEET_ID}").respond(json={"sheets": [
        {"properties": {"sheetId": 0, "title": "Summary"}},
        {"properties": {"sheetId": 77, "title": "Sales 2025"}}]})
    values = respx.get(f"{google.SHEETS_API}/{SHEET_ID}/values/Sales%202025").respond(json={
        "values": [["Region", "Revenue"], ["North", 120.5], ["South"]]})

    out = asyncio.run(GoogleSheets().test({"url": f"{SHEET}/edit#gid=77"}, {"google_key": key}))

    assert out == "Found 2 rows and 2 columns."  # the gid picked the right tab; ragged row padded
    assert values.calls.last.request.headers["Authorization"] == "Bearer ya29.t"
    form = parse_qs(token.calls.last.request.content.decode())
    assert form["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"]
    claims = jwt.decode(form["assertion"][0], options={"verify_signature": False})
    assert claims["scope"] == google.SCOPE and claims["iss"] == key["client_email"]


@respx.mock
def test_unshared_sheet_tells_user_which_email_to_share_with():
    google._tokens.clear()
    key = make_key("pamoq-reader@proj.iam.gserviceaccount.com")
    respx.post(key["token_uri"]).respond(json={"access_token": "t", "expires_in": 3600})
    respx.get(url__startswith=google.SHEETS_API).respond(
        403, json={"error": {"status": "PERMISSION_DENIED"}})
    with pytest.raises(ConnectorError,
                       match="Share it with pamoq-reader@proj.iam.gserviceaccount.com"):
        asyncio.run(GoogleSheets().test({"url": f"{SHEET}/edit"}, {"google_key": key}))


@respx.mock
def test_disabled_sheets_api_explained():
    google._tokens.clear()
    key = make_key()
    respx.post(key["token_uri"]).respond(json={"access_token": "t", "expires_in": 3600})
    respx.get(url__startswith=google.SHEETS_API).respond(
        403, text='{"error": {"message": "Google Sheets API has not been used in project 1"}}')
    with pytest.raises(ConnectorError, match="Sheets API is turned off"):
        asyncio.run(GoogleSheets().test({"url": f"{SHEET}/edit"}, {"google_key": key}))


@respx.mock
def test_revoked_key_explained():
    google._tokens.clear()
    key = make_key()
    respx.post(key["token_uri"]).respond(400, json={"error": "invalid_grant"})
    with pytest.raises(google.GoogleError, match="deleted or disabled"):
        asyncio.run(google.access_token(key))


# --- shared helpers ---------------------------------------------------------------------------------


def test_split_fields_separates_secrets_and_requires_fields():
    url = connectors.get("url")
    split = connectors.split_fields(url, {"url": " https://x.test/a ",
                                          "request": {"auth": {"type": "bearer", "secret": "k"}}})
    assert split.config["url"] == "https://x.test/a" and split.secrets == {"auth": "k"}
    assert split.config["request"]["auth"]["secret"] == ""          # never stored in plain config
    with pytest.raises(ConnectorError, match="Address is required"):
        connectors.split_fields(url, {"request": {}})


def test_secret_hint_never_reveals_the_key():
    assert connectors.secret_hint("sk_test_51ABCDEFGHIJKLMNOPQRSTUVWXYZ0123") == "sk_test_…0123"


def test_catalog_has_no_stripe():
    assert set(connectors.CONNECTORS) == {"google_sheets", "url", "api", "database", "paystack", "flutterwave"}


# --- integration: real dlt load of a paginated JSON API into the dev Postgres -------------------------

WAREHOUSE = os.environ.get("TEST_WAREHOUSE_URL")


class FakeShopAPI(BaseHTTPRequestHandler):
    """250 orders behind ?skip=&limit= paging with a total, a common shop/POS API style."""

    orders: ClassVar[list] = [
        {"id": i, "branch": ["Nairobi", "Mombasa", "Kisumu"][i % 3], "amount_kes": 1000 + i,
         "paid_via": "mpesa" if i % 2 else "card", "items": [{"sku": f"s{i}", "qty": 1}]}
        for i in range(250)]

    def do_GET(self):
        qs = parse_qs(urlparse(self.path).query)
        skip, limit = int(qs.get("skip", ["0"])[0]), int(qs.get("limit", ["100"])[0])
        body = json.dumps({"orders": self.orders[skip:skip + limit], "total": len(self.orders),
                           "skip": skip, "limit": limit}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.mark.skipif(not WAREHOUSE, reason="set TEST_WAREHOUSE_URL to run against dev Postgres")
def test_json_api_sync_end_to_end(tmp_path, monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeShopAPI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # The fake API runs on localhost, which the SSRF guard (rightly) blocks; allow it for this test
    monkeypatch.setattr(netguard, "_resolve", lambda host: ["93.184.215.14"])
    url = f"http://127.0.0.1:{server.server_port}/orders?limit=100"

    slug = f"t_test{uuid.uuid4().hex[:8]}"
    dbname = psycopg.conninfo.conninfo_to_dict(WAREHOUSE)["dbname"]

    async def setup():
        async with await psycopg.AsyncConnection.connect(WAREHOUSE, autocommit=True) as conn:
            await tenants.create_warehouse_space(conn, slug, secrets.token_urlsafe(12), dbname)

    async def teardown():
        async with await psycopg.AsyncConnection.connect(WAREHOUSE, autocommit=True) as conn:
            await tenants.drop_warehouse_space(conn, slug)

    asyncio.run(setup())
    try:
        ctx = connectors.SyncContext(
            schema=slug, loader_role=tenants.loader_role(slug), warehouse_dsn=WAREHOUSE,
            pipelines_dir=str(tmp_path), table_prefix="shop", connection_id=str(uuid.uuid4()))
        synced = asyncio.run(connectors.get("url").sync(ctx, {"url": url, "_name": "Shop"}, {}))
        assert [t.table for t in synced] == ["shop"]

        with psycopg.connect(WAREHOUSE) as conn:
            count = conn.execute(f"SELECT COUNT(*) FROM {slug}.shop").fetchone()[0]
            total = conn.execute(f"SELECT SUM(amount_kes) FROM {slug}.shop").fetchone()[0]
            owner = conn.execute("SELECT tableowner FROM pg_tables WHERE schemaname = %s "
                                 "AND tablename = 'shop'", (slug,)).fetchone()[0]
            readable = conn.execute("SELECT has_table_privilege(%s, %s, 'SELECT')",
                                    (tenants.reader_role(slug), f"{slug}.shop")).fetchone()[0]
        assert count == 250                                   # all three pages followed
        assert total == sum(o["amount_kes"] for o in FakeShopAPI.orders)
        assert owner == tenants.loader_role(slug) and readable

        async def profile():
            from psycopg.rows import dict_row

            from pamoq import autodash
            from pamoq.ingest import Column
            async with await psycopg.AsyncConnection.connect(WAREHOUSE, row_factory=dict_row) as c:
                cols = [Column("branch", "branch", "text"),
                        Column("amount_kes", "amount", "integer")]
                return await autodash.profile_sql(c, slug, "shop", cols)
        prof = {p.name: p for p in asyncio.run(profile())}
        assert prof["branch"].distinct == 3 and prof["branch"].is_category
        assert prof["amount_kes"].rows == 250
    finally:
        server.shutdown()
        asyncio.run(teardown())


# --- incremental syncs ------------------------------------------------------------------------------

class ChangingAPI(BaseHTTPRequestHandler):
    """Records with an updated_at; honours ?updated_since= like many real APIs; remembers the requests."""

    records: ClassVar[list] = []
    seen: ClassVar[list] = []

    def do_GET(self):
        qs = parse_qs(urlparse(self.path).query)
        ChangingAPI.seen.append(qs)
        since = qs.get("updated_since", [None])[0]
        rows = [r for r in self.records if not since or r["updated_at"] >= since]
        body = json.dumps(rows).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def test_incremental_settings_are_validated():
    assert connectors.split_fields(connectors.get("url"), {
        "url": "https://x.test/a", "incremental": {"enabled": True, "cursor_field": "updatedAt", "param": "since"}
    }).config["incremental"] == {"cursor_field": "updatedAt", "primary_key": "id", "param": "since"}
    assert "incremental" not in connectors.split_fields(connectors.get("url"), {
        "url": "https://x.test/a", "incremental": {"enabled": False, "cursor_field": "x"}}).config
    with pytest.raises(ConnectorError, match="changed-at field"):
        connectors.split_fields(connectors.get("url"), {"url": "https://x.test/a",
                                                        "incremental": {"enabled": True, "cursor_field": "a b"}})


@pytest.mark.skipif(not WAREHOUSE, reason="set TEST_WAREHOUSE_URL to run against dev Postgres")
def test_incremental_json_sync_fetches_only_changes(tmp_path, monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), ChangingAPI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(netguard, "_resolve", lambda host: ["93.184.215.14"])
    ChangingAPI.records = [{"id": i, "status": "open", "updated_at": f"2025-01-0{i}T10:00:00Z"} for i in range(1, 6)]
    ChangingAPI.seen = []
    slug = f"t_test{uuid.uuid4().hex[:8]}"
    dbname = psycopg.conninfo.conninfo_to_dict(WAREHOUSE)["dbname"]

    async def admin(fn):
        async with await psycopg.AsyncConnection.connect(WAREHOUSE, autocommit=True) as conn:
            await fn(conn, slug)

    asyncio.run(admin(lambda c, s: tenants.create_warehouse_space(c, s, secrets.token_urlsafe(12), dbname)))
    try:
        config = {"url": f"http://127.0.0.1:{server.server_port}/tickets", "_name": "Tickets",
                  "incremental": {"cursor_field": "updated_at", "primary_key": "id", "param": "updated_since"}}
        ctx = connectors.SyncContext(schema=slug, loader_role=tenants.loader_role(slug), warehouse_dsn=WAREHOUSE,
                                     pipelines_dir=str(tmp_path), table_prefix="tickets", connection_id=str(uuid.uuid4()))
        asyncio.run(connectors.get("url").sync(ctx, config, {}))
        first_cursor = ctx.state["tables"]["tickets"]["cursor"]
        assert first_cursor == "2025-01-05T10:00:00Z" and "full_at" in ctx.state["tables"]["tickets"]

        # One record changes, one is added; the next sync asks only for what changed since then
        ChangingAPI.records[1] = {"id": 2, "status": "closed", "updated_at": "2025-02-01T09:00:00Z"}
        ChangingAPI.records.append({"id": 6, "status": "open", "updated_at": "2025-02-02T09:00:00Z"})
        ChangingAPI.seen = []
        asyncio.run(connectors.get("url").sync(ctx, config, {}))
        assert ChangingAPI.seen[-1]["updated_since"] == [first_cursor]
        with psycopg.connect(WAREHOUSE) as conn:
            rows = dict(conn.execute(f"SELECT id, status FROM {slug}.tickets").fetchall())
        assert rows == {1: "open", 2: "closed", 3: "open", 4: "open", 5: "open", 6: "open"}   # merged, no duplicates
        assert ctx.state["tables"]["tickets"]["cursor"] == "2025-02-02T09:00:00Z"
    finally:
        server.shutdown()
        asyncio.run(admin(tenants.drop_warehouse_space))


@pytest.mark.skipif(not WAREHOUSE, reason="set TEST_WAREHOUSE_URL to run against dev Postgres")
def test_unchanged_file_is_not_reloaded(tmp_path):
    slug = f"t_test{uuid.uuid4().hex[:8]}"
    dbname = psycopg.conninfo.conninfo_to_dict(WAREHOUSE)["dbname"]

    async def admin(fn):
        async with await psycopg.AsyncConnection.connect(WAREHOUSE, autocommit=True) as conn:
            await fn(conn, slug)

    asyncio.run(admin(lambda c, s: tenants.create_warehouse_space(c, s, secrets.token_urlsafe(12), dbname)))
    try:
        ctx = connectors.SyncContext(schema=slug, loader_role=tenants.loader_role(slug), warehouse_dsn=WAREHOUSE,
                                     pipelines_dir=str(tmp_path), table_prefix="sheet", connection_id="x")
        data = b"branch,amount\nNairobi,10\nMombasa,20\n"
        assert asyncio.run(connectors.load_file_bytes(ctx, "s.csv", data, "sheet")) is not None
        assert asyncio.run(connectors.load_file_bytes(ctx, "s.csv", data, "sheet")) is None        # skipped
        assert asyncio.run(connectors.load_file_bytes(ctx, "s.csv", data + b"Kisumu,5\n", "sheet")) is not None
    finally:
        asyncio.run(admin(tenants.drop_warehouse_space))
