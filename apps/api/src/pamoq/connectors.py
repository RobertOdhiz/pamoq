"""Connectors: pull data from a linked platform into the tenant's warehouse schema.

Each connector declares the form fields the UI shows, can test credentials before saving, and
syncs into tables named <table_prefix>_<resource>. Loading always happens as the tenant's loader
role, so new tables are owned by the tenant and readable by its read-only role automatically.
"""

import asyncio
import copy
import datetime as dt
import hashlib
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote

import dlt
import httpx
import psycopg
import requests
from dlt.sources.helpers.rest_client import RESTClient
from dlt.sources.helpers.rest_client.paginators import OffsetPaginator
from psycopg.conninfo import conninfo_to_dict

from pamoq import cleaning, dbconnect, google, incremental, ingest, request, sheet_tabs, tenants
from pamoq.netguard import GuardedSession, UnsafeURL, httpx_guard

HTTP_TIMEOUT = 30.0
MAX_PAGES = 200


class ConnectorError(ValueError):
    """A problem the user can fix; the message is shown to them."""


@dataclass
class FieldSpec:
    name: str
    label: str
    kind: str = "text"            # text | url | secret | lines | request (auth, headers, params, body)
    placeholder: str = ""
    help: str = ""
    required: bool = True
    options: tuple = ()           # choices: (value, label, ticked by default)


@dataclass
class SyncContext:
    schema: str                   # tenant schema
    loader_role: str
    warehouse_dsn: str            # admin DSN; loads run as loader_role
    pipelines_dir: str
    table_prefix: str
    connection_id: str
    # Remembered between syncs (connections.sync_state); connectors read and update it in place
    state: dict = field(default_factory=dict)


@dataclass
class SyncedTable:
    table: str
    name: str                     # display name for the dataset
    cleaning: dict | None = None  # what pamoq changed on the way in (file-based sources)
    unchanged: bool = False       # same content as last time: nothing was reloaded


class Connector(Protocol):
    kind: str
    title: str
    description: str
    fields: tuple[FieldSpec, ...]

    async def test(self, config: dict, secrets: dict) -> str: ...
    async def sync(self, ctx: SyncContext, config: dict, secrets: dict) -> list[SyncedTable]: ...


def catalog_entry(c: Connector) -> dict:
    return {"kind": c.kind, "title": c.title, "description": c.description,
            "fields": [asdict(f) for f in c.fields]}


def secret_hint(value: str) -> str:
    value = value.strip()
    return f"{value[:8]}…{value[-4:]}" if len(value) > 16 else "…" + value[-2:]


# --- shared loaders ------------------------------------------------------------------------------

async def load_file_bytes(ctx: SyncContext, filename: str, data: bytes, table: str) -> dict | None:
    """CSV/Excel bytes → typed table, replacing the previous copy (same path as uploads).
    Returns None, without touching anything, when the content is exactly what was loaded last time:
    sheets and CSV links have no "changed since", so this is how their syncs stay light."""
    digest = hashlib.sha256(data).hexdigest()
    files = ctx.state.setdefault("files", {})
    if files.get(table) == digest and await _table_exists(ctx, table):
        return None
    try:
        df = await asyncio.to_thread(ingest.read_file, filename, data)
    except ingest.IngestError as e:
        raise ConnectorError(str(e)) from None
    # Synced files get pamoq's standard cleaning automatically (uploads let people review it)
    preview = await asyncio.to_thread(cleaning.preview, df)
    choices = [cleaning.ColumnChoice(True, c["label"], c["type"], True) for c in preview["columns"]]
    cleaned, columns = await asyncio.to_thread(cleaning.prepare, df, choices, False)
    typed, _ = await asyncio.to_thread(ingest.apply_types, cleaned, columns)
    async with await psycopg.AsyncConnection.connect(ctx.warehouse_dsn, autocommit=True) as conn:
        await ingest.load_table(conn, schema=ctx.schema, owner_role=ctx.loader_role,
                                table=table, df=typed, columns=columns, replace=True)
    files[table] = digest
    return cleaning.report(preview, "sync")


def synced(table: str, name: str, record: dict | None) -> "SyncedTable":
    return SyncedTable(table, name, record, unchanged=record is None)


async def _table_exists(ctx: SyncContext, table: str) -> bool:
    async with await psycopg.AsyncConnection.connect(ctx.warehouse_dsn) as conn:
        row = await (await conn.execute("SELECT to_regclass(%s) IS NOT NULL",
                                        (f'"{ctx.schema}"."{table}"',))).fetchone()
    return bool(row[0])


async def _newest(ctx: SyncContext, table: str, column: str):
    """The largest value of `column` in a loaded table, or None (no table, no such column)."""
    async with await psycopg.AsyncConnection.connect(ctx.warehouse_dsn) as conn:
        exists = await (await conn.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_schema = %s AND table_name = %s "
            "AND column_name = %s", (ctx.schema, table, column))).fetchone()
        if not exists:
            return None
        row = await (await conn.execute(psycopg.sql.SQL("SELECT max({}) FROM {}").format(
            psycopg.sql.Identifier(column), psycopg.sql.Identifier(ctx.schema, table)))).fetchone()
    return row[0]


def incremental_plan(ctx: SyncContext, config: dict, table: str, now: dt.datetime) -> tuple[str, str | None, dict]:
    """(write disposition, primary key, extra query parameters) for one table of a JSON source."""
    inc = config.get("incremental")
    if not inc:
        return "replace", None, {}
    st = ctx.state.setdefault("tables", {}).get(table, {})
    key = incremental.column_name(inc["primary_key"])
    if incremental.full_refresh_due(st, now):
        return "replace", key, {}
    params = {inc["param"]: st["cursor"]} if inc.get("param") and st.get("cursor") else {}
    return "merge", key, params


async def prepare_merge(ctx: SyncContext, plans) -> None:
    """dlt merges through a staging schema, which the loader role can't create on its own."""
    if any(p[0] == "merge" for p in plans):
        async with await psycopg.AsyncConnection.connect(ctx.warehouse_dsn, autocommit=True) as conn:
            await tenants.ensure_staging(conn, ctx.schema)


async def remember_cursors(ctx: SyncContext, config: dict, plans: dict[str, str], now: dt.datetime) -> None:
    """After a load: the newest cursor value per table, and when it was last reloaded in full."""
    inc = config.get("incremental")
    if not inc:
        return
    column = incremental.column_name(inc["cursor_field"])
    tables = ctx.state.setdefault("tables", {})
    for table, disposition in plans.items():
        st = tables.setdefault(table, {})
        if disposition == "replace":
            st["full_at"] = now.isoformat()
        st["cursor"] = incremental.as_param(await _newest(ctx, table, column)) or st.get("cursor")


def dlt_pipeline(ctx: SyncContext) -> dlt.Pipeline:
    info = conninfo_to_dict(ctx.warehouse_dsn)
    creds = (f"postgresql://{quote(info['user'])}:{quote(info.get('password', ''))}@"
             f"{info.get('host', 'localhost')}:{info.get('port', 5432)}/{info['dbname']}"
             f"?options={quote(f'-c role={ctx.loader_role}')}")
    Path(ctx.pipelines_dir).mkdir(parents=True, exist_ok=True)
    return dlt.pipeline(pipeline_name=f"c_{ctx.connection_id.replace('-', '')}",
                        destination=dlt.destinations.postgres(creds), dataset_name=ctx.schema,
                        pipelines_dir=ctx.pipelines_dir, progress=None)


def loaded_tables(pipeline: dlt.Pipeline, prefix: str) -> list[str]:
    """Top-level data tables this pipeline produced (no dlt internals, no nested child tables)."""
    return sorted(t["name"] for t in pipeline.default_schema.data_tables()
                  if t["name"].startswith(prefix) and "__" not in t["name"])


def http_error(e: httpx.HTTPError, what: str, used_key: bool = True) -> ConnectorError:
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        if code in (401, 403) and used_key:
            return ConnectorError(f"{what} rejected the key ({code}). Check it's correct and has read access.")
        if code in (401, 403):
            return ConnectorError(f"{what} needs permission ({code}). Add an API key, or check the link is public.")
        if code == 404:
            return ConnectorError(f"{what} says this address doesn't exist (404).")
        return ConnectorError(f"{what} returned an error ({code}).")
    return ConnectorError(f"Couldn't reach {what}. Check the address and your connection.")


# --- Google Sheets --------------------------------------------------------------------------------

SHEET_RE = re.compile(r"docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]{20,})")
GID_RE = re.compile(r"[#&?]gid=(\d+)")


class GoogleSheets:
    kind = "google_sheets"
    title = "Google Sheets"
    description = "Private sheets shared with a service account, or sheets anyone with the link can view."
    fields = (
        FieldSpec("url", "Sheet link", "url", "https://docs.google.com/spreadsheets/d/…",
                  "Copy the link from the address bar. With private access pamoq can use every tab; "
                  "with a public link it reads the tab that's open in the link."),
        FieldSpec("service_account", "Access", "service_account", required=False),
        FieldSpec("tabs", "Tabs", "sheet_tabs", required=False),
    )

    @staticmethod
    def parse_link(link: str) -> tuple[str, int | None]:
        m = SHEET_RE.search(link or "")
        if not m:
            raise ConnectorError("That doesn't look like a Google Sheets link.")
        gid = GID_RE.search(link)
        return m.group(1), int(gid.group(1)) if gid else None

    @classmethod
    def export_url(cls, link: str) -> str:
        sheet_id, gid = cls.parse_link(link)
        return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid or 0}"

    async def _fetch(self, config: dict, secrets: dict) -> bytes:
        if secrets.get("google_key"):
            sheet_id, gid = self.parse_link(config.get("url", ""))
            try:
                data, _ = await google.fetch_sheet_csv(secrets["google_key"], sheet_id, gid)
                return data
            except google.GoogleError as e:
                raise ConnectorError(str(e)) from None
        return await self._fetch_public(config)

    async def _fetch_public(self, config: dict) -> bytes:
        url = self.export_url(config.get("url", ""))
        private = ("pamoq can't open this sheet. Either set sharing to “Anyone with the link can "
                   "view”, or choose a service account and share the sheet with it.")
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True) as http:
                r = await http.get(url)
                r.raise_for_status()
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403, 404):
                raise ConnectorError(private) from None
            raise http_error(e, "Google Sheets") from None
        except httpx.HTTPError as e:
            raise http_error(e, "Google Sheets") from None
        if "text/html" in r.headers.get("content-type", ""):
            raise ConnectorError(private)
        return r.content

    @staticmethod
    def _multi(config: dict, secrets: dict) -> bool:
        return bool(secrets.get("google_key")) and (config.get("tabs") or {}).get("mode") in ("auto", "pick")

    async def tabs(self, config: dict, secrets: dict) -> tuple[str, list[sheet_tabs.TabInfo]]:
        """Every tab with pamoq's view of whether it holds data (service-account access only)."""
        if not secrets.get("google_key"):
            raise ConnectorError("Listing a sheet's tabs needs private access with a service account. "
                                 "With “Anyone with the link”, pamoq reads the tab in the link.")
        sheet_id, _ = self.parse_link(config.get("url", ""))
        try:
            title, raw = await google.list_tabs(secrets["google_key"], sheet_id)
        except google.GoogleError as e:
            raise ConnectorError(str(e)) from None
        return title, sheet_tabs.assess_all(raw)

    async def _plan(self, config: dict, secrets: dict) -> sheet_tabs.Plan:
        _, infos = await self.tabs(config, secrets)
        _, gid = self.parse_link(config.get("url", ""))
        plan = sheet_tabs.plan(infos, config.get("tabs") or {}, gid)
        if not plan.items:
            raise ConnectorError("None of the chosen tabs has data pamoq can analyse. "
                                 "Choose the tabs yourself, or check the sheet.")
        return plan

    async def test(self, config: dict, secrets: dict) -> str:
        if self._multi(config, secrets):
            plan = await self._plan(config, secrets)
            tabs = [t.title for _, ts in plan.items for t in ts]
            shown = ", ".join(tabs[:6]) + (f" and {len(tabs) - 6} more" if len(tabs) > 6 else "")
            return (f"Found {len(tabs)} tab{'s' if len(tabs) != 1 else ''} with data ({shown}), "
                    f"making {len(plan.items)} dataset{'s' if len(plan.items) != 1 else ''}.")
        data = await self._fetch(config, secrets)
        try:
            df = await asyncio.to_thread(ingest.read_file, "sheet.csv", data)
        except ingest.IngestError as e:
            raise ConnectorError(str(e)) from None
        return f"Found {df.height:,} rows and {df.width} columns."

    async def sync(self, ctx: SyncContext, config: dict, secrets: dict) -> list[SyncedTable]:
        name = config.get("_name") or "Google Sheet"
        if not self._multi(config, secrets):
            data = await self._fetch(config, secrets)
            record = await load_file_bytes(ctx, "sheet.csv", data, ctx.table_prefix)
            return [synced(ctx.table_prefix, name, record)]
        # Several tabs: each chosen tab (or group of tabs with the same columns) becomes a dataset.
        # In "auto" mode the choice is made again on every sync, so new tabs (next month) join in.
        plan = await self._plan(config, secrets)
        sheet_id, _ = self.parse_link(config.get("url", ""))
        titles = [t.title for _, ts in plan.items for t in ts]
        try:
            values = await google.fetch_tabs(secrets["google_key"], sheet_id, titles)
        except google.GoogleError as e:
            raise ConnectorError(str(e)) from None
        out, used = [], set()
        for label, tabs in plan.items:
            rows = sheet_tabs.combine([(t, values.get(t.title, [])) for t in tabs])
            slug = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:24] or "tab"
            table = f"{ctx.table_prefix}_{slug}"[:60]
            while table in used:
                table = table[:57] + f"_{len(used)}"
            used.add(table)
            record = await load_file_bytes(ctx, "sheet.csv", google.to_csv(rows), table)
            out.append(synced(table, f"{name} · {label}", record))
        return out


# --- Any JSON/CSV URL --------------------------------------------------------------------------------

class UrlSource:
    kind = "url"
    title = "JSON or CSV link"
    description = "Any web address that returns a CSV file or a JSON list. Add authorization, headers or parameters if it needs them."
    fields = (
        FieldSpec("url", "Address", "url", "https://api.example.com/v1/orders"),
        FieldSpec("request", "Request", "request", required=False),
        FieldSpec("incremental", "Only new and changed records", "incremental", required=False),
    )

    @staticmethod
    def _url(config: dict) -> str:
        url = (config.get("url") or "").strip()
        if not re.match(r"^https?://", url):
            raise ConnectorError("Enter a full address starting with https://")
        return url

    async def _head(self, config: dict, secrets: dict) -> httpx.Response:
        req = request.prepare(config, secrets)
        try:
            # The guard hook checks every hop (redirects too) against internal addresses
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True,
                                         event_hooks={"request": [httpx_guard]}) as http:
                r = await http.get(self._url(config), headers=req.headers, params=req.params)
                r.raise_for_status()
                return r
        except UnsafeURL as e:
            raise ConnectorError(str(e)) from None
        except httpx.HTTPError as e:
            raise http_error(e, "That address", used_key=req.authenticated) from None

    @staticmethod
    def guess_paginator(r: httpx.Response):
        """Common offset style dlt doesn't auto-detect: {"items": [...], "total", "skip", "limit"}."""
        try:
            body = r.json()
        except ValueError:
            return None
        if isinstance(body, dict) and {"total", "limit"} <= body.keys():
            offset_key = "skip" if "skip" in body else "offset" if "offset" in body else None
            if offset_key and isinstance(body["limit"], int) and body["limit"] > 0:
                return OffsetPaginator(limit=body["limit"], offset_param=offset_key,
                                       limit_param="limit", total_path="total")
        return None

    @staticmethod
    def _is_json(r: httpx.Response) -> bool:
        return "json" in r.headers.get("content-type", "") or r.content.lstrip()[:1] in (b"[", b"{")

    async def test(self, config: dict, secrets: dict) -> str:
        r = await self._head(config, secrets)
        if self._is_json(r):
            return "Found JSON data."
        df = await asyncio.to_thread(ingest.read_file, "data.csv", r.content)
        return f"Found {df.height:,} rows and {df.width} columns."

    async def sync(self, ctx: SyncContext, config: dict, secrets: dict) -> list[SyncedTable]:
        r = await self._head(config, secrets)
        name = config.get("_name") or "Linked data"
        if not self._is_json(r):
            record = await load_file_bytes(ctx, "data.csv", r.content, ctx.table_prefix)
            return [synced(ctx.table_prefix, name, record)]

        url = self._url(config)
        req = request.prepare(config, secrets)
        paginator = self.guess_paginator(r)
        now = dt.datetime.now(dt.UTC)
        disposition, key, since = incremental_plan(ctx, config, ctx.table_prefix, now)
        await prepare_merge(ctx, [(disposition,)])

        @dlt.resource(name=ctx.table_prefix, write_disposition=disposition, primary_key=key)
        def records():
            # dlt detects where the list of records is (and the paging style if we couldn't)
            client = RESTClient(base_url=url, headers=req.headers, paginator=paginator,
                                session=GuardedSession())
            for i, page in enumerate(client.paginate("", method="GET", params={**req.params, **since})):
                if i >= MAX_PAGES:
                    break
                yield page

        pipeline = dlt_pipeline(ctx)
        try:
            await asyncio.to_thread(pipeline.run, records(), table_name=ctx.table_prefix)
            await remember_cursors(ctx, config, {ctx.table_prefix: disposition}, now)
        except Exception as e:
            # dlt wraps errors raised inside resources; surface our guard's message if that's the cause
            cause = e
            while cause is not None and not isinstance(cause, UnsafeURL):
                cause = cause.__cause__ or cause.__context__
            if cause is not None:
                raise ConnectorError(str(cause)) from None
            raise
        return [SyncedTable(t, name) for t in loaded_tables(pipeline, ctx.table_prefix)]


# --- An API with several routes ------------------------------------------------------------------

MAX_ROUTES = 20
MAX_PARENT_ITEMS = 200      # child routes ({id}) are fetched once per parent record, up to this many
ROUTE_RE = re.compile(r"^/[A-Za-z0-9_\-./{}]*$")
PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


@dataclass
class Route:
    path: str                    # "/orders/{id}/items"
    slug: str                    # "orders_items"
    parent: str | None = None    # "/orders"
    key: str | None = None       # "id": the parent field that fills the placeholder


def parse_routes(text: str) -> list[Route]:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        raise ConnectorError("Add at least one route, e.g. /orders")
    if len(lines) > MAX_ROUTES:
        raise ConnectorError(f"Add up to {MAX_ROUTES} routes per connection.")
    routes: list[Route] = []
    for ln in lines:
        path = ln if ln.startswith("/") else "/" + ln
        path = path.split("?")[0].rstrip("/") or "/"
        if not ROUTE_RE.match(path) or ".." in path or "//" in path:
            raise ConnectorError(f"“{ln}” isn't a route. Write paths like /orders or /orders/{{id}}/items.")
        holes = PLACEHOLDER_RE.findall(path)
        if len(holes) > 1:
            raise ConnectorError(f"“{ln}”: use at most one {{placeholder}} per route.")
        parent = key = None
        if holes:
            key = holes[0]
            parent = path[:path.index("{")].rstrip("/")
            if parent not in [r.path for r in routes] and parent not in [
                    (x if x.startswith("/") else "/" + x).rstrip("/") for x in lines]:
                raise ConnectorError(f"“{ln}” needs its parent route {parent} in the list too.")
        slug = re.sub(r"[^a-z0-9]+", "_", PLACEHOLDER_RE.sub("", path).lower()).strip("_")[:40] or "root"
        if slug in [r.slug for r in routes]:
            raise ConnectorError(f"“{ln}” is listed twice.")
        routes.append(Route(path, slug, parent, key))
    return routes


class ApiRoutes:
    kind = "api"
    title = "API with several routes"
    description = "One base address and one set of request settings, with a list of routes (e.g. /orders, /customers). Each route becomes a dataset."
    fields = (
        FieldSpec("base_url", "Base address", "url", "https://api.example.com/v1"),
        FieldSpec("routes", "Routes", "lines", "/orders\n/customers\n/orders/{id}/items",
                  "One per line. A route with {id} is fetched for each record of the route before it "
                  "(e.g. each order's items). Routes must return JSON."),
        FieldSpec("request", "Request", "request", required=False),
        FieldSpec("incremental", "Only new and changed records", "incremental", required=False),
    )

    @staticmethod
    def _base(config: dict) -> str:
        url = (config.get("base_url") or "").strip().rstrip("/")
        if not re.match(r"^https?://", url):
            raise ConnectorError("Enter the base address starting with https://")
        return url

    def _client(self, config: dict, secrets: dict) -> RESTClient:
        return RESTClient(base_url=self._base(config), headers=request.prepare(config, secrets).headers,
                          session=GuardedSession())

    async def test(self, config: dict, secrets: dict) -> str:
        routes = parse_routes(config.get("routes", ""))
        first = next(r for r in routes if not r.parent)
        req = request.prepare(config, secrets)
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True,
                                         event_hooks={"request": [httpx_guard]}) as http:
                r = await http.get(self._base(config) + first.path, headers=req.headers, params=req.params)
                r.raise_for_status()
        except UnsafeURL as e:
            raise ConnectorError(str(e)) from None
        except httpx.HTTPError as e:
            raise http_error(e, f"The API ({first.path})", used_key=req.authenticated) from None
        if not UrlSource._is_json(r):
            raise ConnectorError(f"{first.path} didn't return JSON.")
        n = len(routes)
        return f"{first.path} answered with JSON. {n} route{'s' if n != 1 else ''} will be synced."

    async def sync(self, ctx: SyncContext, config: dict, secrets: dict) -> list[SyncedTable]:
        routes = parse_routes(config.get("routes", ""))
        name = config.get("_name") or "API"
        by_path = {r.path: r for r in routes}

        # Paging styles dlt doesn't detect on its own ({"users": [...], "total", "skip", "limit"}),
        # guessed once per top-level route from its first response
        paginators = {}
        req = request.prepare(config, secrets)
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True,
                                     event_hooks={"request": [httpx_guard]}) as http:
            for r in routes:
                if r.parent:
                    continue
                try:
                    paginators[r.path] = UrlSource.guess_paginator(await http.get(
                        self._base(config) + r.path, headers=req.headers, params=req.params))
                except (httpx.HTTPError, UnsafeURL):
                    paginators[r.path] = None   # the sync itself reports the problem

        def pages(client: RESTClient, path: str, extra: dict | None = None):
            # paginators keep state, so every walk through a route gets its own copy
            for i, page in enumerate(client.paginate(path, method="GET", params={**req.params, **(extra or {})},
                                                     paginator=copy.deepcopy(paginators.get(path)))):
                if i >= MAX_PAGES:
                    break
                yield page

        # Incremental settings apply to the top-level routes; child routes ({id}) are reloaded whole
        now = dt.datetime.now(dt.UTC)
        plans = {f"{ctx.table_prefix}_{r.slug}": incremental_plan(ctx, config, f"{ctx.table_prefix}_{r.slug}", now)
                 for r in routes if not r.parent}
        await prepare_merge(ctx, plans.values())

        def make(route: Route):
            table = f"{ctx.table_prefix}_{route.slug}"
            disposition, key, since = plans.get(table, ("replace", None, {}))

            @dlt.resource(name=table, write_disposition=disposition, primary_key=key)
            def records():
                client = self._client(config, secrets)
                if not route.parent:
                    yield from pages(client, route.path, since)
                    return
                # Child route: once per parent record, tagged with the parent's key so the two link
                parent_slug = by_path[route.parent].slug
                seen = 0
                for page in pages(client, route.parent):
                    for item in page:
                        if seen >= MAX_PARENT_ITEMS:
                            return
                        value = item.get(route.key) if isinstance(item, dict) else None
                        if value is None:
                            continue
                        seen += 1
                        path = route.path.replace("{" + route.key + "}", quote(str(value), safe=""))
                        for child in pages(client, path):
                            yield [{**c, f"{parent_slug}_{route.key}": value} if isinstance(c, dict)
                                   else {"value": c, f"{parent_slug}_{route.key}": value} for c in child]
            return records

        pipeline = dlt_pipeline(ctx)
        try:
            await asyncio.to_thread(pipeline.run, [make(r) for r in routes])
            await remember_cursors(ctx, config, {t: p[0] for t, p in plans.items()}, now)
        except Exception as e:
            cause = e
            while cause is not None and not isinstance(cause, (UnsafeURL, requests.RequestException)):
                cause = cause.__cause__ or cause.__context__
            if isinstance(cause, UnsafeURL):
                raise ConnectorError(str(cause)) from None
            if isinstance(cause, requests.HTTPError) and cause.response is not None:
                code, url = cause.response.status_code, cause.response.url
                route = "/" + url.split(self._base(config), 1)[-1].lstrip("/") if url else "a route"
                if code in (401, 403):
                    raise ConnectorError(f"The API refused {route} ({code}). Check the key has read access.") from None
                if code == 404:
                    raise ConnectorError(f"The API says {route} doesn't exist (404). Check the route.") from None
                raise ConnectorError(f"The API returned an error for {route} ({code}).") from None
            if isinstance(cause, requests.RequestException):
                raise ConnectorError("Couldn't reach the API. Check the base address.") from None
            raise
        names = {f"{ctx.table_prefix}_{r.slug}": f"{name} · {r.path}" for r in routes}
        return [SyncedTable(t, names.get(t, f"{name} · {t.removeprefix(ctx.table_prefix + '_')}"))
                for t in loaded_tables(pipeline, ctx.table_prefix)]


# --- Databases -------------------------------------------------------------------------------------



class Database:
    """A PostgreSQL, MySQL/MariaDB or MongoDB database, always through a read-only account over
    verified TLS (see dbconnect). Live (default): pamoq queries the database when a dashboard or
    question needs it and keeps only short-lived, encrypted results. Replica: pamoq keeps a copy of
    the chosen tables in the workspace and keeps it in sync (see replica.py)."""
    kind = "database"
    title = "Database"
    description = ("PostgreSQL, MySQL / MariaDB or MongoDB, with a read-only account. Query it live "
                   "(your data stays in your database) or keep a replica in pamoq.")
    fields = (FieldSpec("database", "Database", "database"),)

    @staticmethod
    def engine(config: dict, secrets: dict):
        from pamoq.config import get_settings
        return dbconnect.engine_for(config, secrets, get_settings().db_allow_private_hosts)

    async def tables(self, config: dict, secrets: dict) -> list[dbconnect.TableInfo]:
        """Checks the account can only read, then lists what it can see."""
        try:
            db = self.engine(config, secrets)
            spec = dbconnect.spec_of(config)
            await db.check_read_only(allow_replication=spec.mode == "replica" and spec.change_log)
            return await db.tables()
        except dbconnect.DbError as e:
            raise ConnectorError(str(e)) from None

    @staticmethod
    def chosen(config: dict, tables: list[dbconnect.TableInfo]) -> list[dbconnect.TableInfo]:
        wanted = config.get("tables") or []
        usable = [t for t in tables if t.columns]
        return [t for t in usable if t.name in wanted] if wanted else usable[:20]

    async def test(self, config: dict, secrets: dict) -> str:
        tables = await self.tables(config, secrets)
        chosen = self.chosen(config, tables)
        spec = dbconnect.spec_of(config)
        if not tables:
            raise ConnectorError("Connected, but this account can't see any tables. Grant it SELECT on the "
                                 "tables pamoq should read.")
        names = ", ".join(t.name for t in chosen[:6]) + ("…" if len(chosen) > 6 else "")
        return (f"Connected securely to {dbconnect.ENGINES[spec.engine]['title']} as {spec.user}: the account "
                f"can only read. {len(chosen)} of {len(tables)} table{'s' if len(tables) != 1 else ''} "
                f"will be used: {names}.")

    async def sync(self, ctx: SyncContext, config: dict, secrets: dict) -> list[SyncedTable]:
        """Never called: live connections are registered by sync.register_live and replicas are
        kept in sync by sync.sync_replica (see replica.py)."""
        raise ConnectorError("Database connections sync through the live or replica path.")


def _quote(ident: str, mark: str) -> str:
    return mark + ident.replace(mark, mark + mark) + mark


# Payment platforms build on the helpers above, so they're imported last
from pamoq.payments import Flutterwave, Paystack

CONNECTORS: dict[str, Connector] = {c.kind: c for c in (GoogleSheets(), UrlSource(), ApiRoutes(), Database(),
                                                        Paystack(), Flutterwave())}


def get(kind: str) -> Connector:
    if kind not in CONNECTORS:
        raise ConnectorError(f"Unknown connector '{kind}'.")
    return CONNECTORS[kind]


def _first_error(e: Exception) -> str:
    """Pydantic errors → the first message, in plain words."""
    errors = getattr(e, "errors", None)
    if callable(errors):
        first = errors()[0]
        return str(first.get("msg", "Check the request settings.")).removeprefix("Value error, ")
    return str(e)


@dataclass
class SplitInput:
    config: dict[str, Any] = field(default_factory=dict)
    secrets: dict[str, str] = field(default_factory=dict)


def split_fields(connector: Connector, values: dict[str, Any]) -> SplitInput:
    """Separates submitted form values into plain config and secrets; checks required fields."""
    out = SplitInput()
    for f in connector.fields:
        v = values.get(f.name)
        v = v.strip() if isinstance(v, str) else v
        if f.kind == "sheet_tabs":
            if isinstance(v, dict) and v.get("mode") in ("auto", "pick", "link"):
                gids = [int(g) for g in (v.get("gids") or []) if str(g).lstrip("-").isdigit()][:100]
                if v["mode"] == "pick" and not gids:
                    raise ConnectorError("Choose at least one tab.")
                out.config["tabs"] = {"mode": v["mode"], "gids": gids, "combine": bool(v.get("combine", True))}
            continue
        if f.kind == "choices":
            allowed = {o[0] for o in f.options}
            picked = [x for x in (v if isinstance(v, list) else []) if x in allowed]
            if picked:
                out.config[f.name] = picked
            continue
        if f.kind == "incremental":
            try:
                inc = incremental.parse(v)
            except incremental.IncrementalError as e:
                raise ConnectorError(str(e)) from None
            if inc:
                out.config["incremental"] = inc
            continue
        if f.kind == "database":
            try:
                config, found = dbconnect.split(v)
            except dbconnect.DbError as e:
                raise ConnectorError(str(e)) from None
            out.config.update(config)
            out.secrets.update(found)
            continue
        if f.kind == "request":
            try:
                out.config["request"], found = request.split(v if isinstance(v, dict) else None)
            except (request.RequestError, ValueError) as e:
                raise ConnectorError(_first_error(e)) from None
            out.secrets.update(found)
            continue
        if f.required and not v:
            raise ConnectorError(f"{f.label} is required.")
        if v:
            (out.secrets if f.kind == "secret" else out.config)[f.name] = v
    return out
