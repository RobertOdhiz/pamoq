"""Payment platforms used across Africa: Paystack and Flutterwave.

Each is a ready-made API connection: the person pastes a secret key and ticks what to bring in
(transactions, customers, refunds...). pamoq then:

- only ever sends GET requests, only to the platform's own API address (fixed here, not editable),
  so the key can't be pointed anywhere else; the network guard enforces GET on every request too;
- reads money amounts the way the platform means them (Paystack sends kobo/pesewas/cents);
- after the first full load, asks only for records created since the last sync (minus a two-day
  overlap, so payments that settle late are updated) and merges them by id; once a week it reloads
  everything.

Neither platform offers read-only keys, so the secret key is encrypted at rest like every other
secret, never shown again, and the docs say plainly what it could do if it leaked.

M-Pesa (Daraja) has no API to list past transactions, so it isn't a connector: people upload the
statement exported from the M-PESA Org Portal, which pamoq reads like any spreadsheet.
"""

import asyncio
import datetime as dt
import re
from dataclasses import dataclass
from typing import ClassVar

import dlt
import httpx
import requests
from dlt.sources.helpers.rest_client import RESTClient
from dlt.sources.helpers.rest_client.paginators import PageNumberPaginator

from pamoq.connectors import (
    HTTP_TIMEOUT,
    ConnectorError,
    FieldSpec,
    SyncContext,
    SyncedTable,
    dlt_pipeline,
    incremental_plan,
    loaded_tables,
    prepare_merge,
    remember_cursors,
)
from pamoq.netguard import GuardedSession, UnsafeURL, httpx_guard

MAX_PAGES = 1000
OVERLAP = dt.timedelta(days=2)     # payments settle (and fail) a while after they're created


@dataclass(frozen=True)
class Resource:
    slug: str                      # "transactions": also the table name suffix
    path: str                      # "/transaction"
    title: str
    default: bool = False
    cents: tuple[str, ...] = ()    # amount fields sent in the currency's subunit
    since: bool = True             # supports the platform's "created from" filter


class PaymentApi:
    kind = ""
    title = ""
    description = ""
    BASE = ""
    RESOURCES: tuple[Resource, ...] = ()
    KEY = re.compile(r".+")
    KEY_HINT = ""
    PER_PAGE: ClassVar[dict] = {}
    TOTAL_PAGES = ""               # where the response says how many pages there are
    CURSOR = "created_at"          # the field records are filtered and ordered by
    DATE_ONLY = False              # "from" takes a date, not a time

    @property
    def fields(self) -> tuple[FieldSpec, ...]:
        return (
            FieldSpec("secret_key", "Secret key", "secret", self.KEY_HINT,
                      f"From your {self.title} dashboard (Settings → API keys). pamoq only reads with it."),
            FieldSpec("resources", "What to bring in", "choices", required=False,
                      options=tuple((r.slug, r.title, r.default) for r in self.RESOURCES)),
        )

    def chosen(self, config: dict) -> list[Resource]:
        wanted = set(config.get("resources") or [])
        picked = [r for r in self.RESOURCES if r.slug in wanted]
        return picked or [r for r in self.RESOURCES if r.default]

    def check_key(self, key: str) -> str:
        key = (key or "").strip()
        if not self.KEY.match(key):
            raise ConnectorError(self.key_problem(key))
        return key

    def key_problem(self, key: str) -> str:
        return f"That doesn't look like a {self.title} secret key ({self.KEY_HINT})."

    def headers(self, secrets: dict) -> dict:
        return {"Authorization": f"Bearer {self.check_key(secrets.get('secret_key', ''))}", "Accept": "application/json"}

    def since_param(self, cursor: str | None) -> dict:
        if not cursor:
            return {}
        try:
            when = dt.datetime.fromisoformat(cursor) - OVERLAP
        except ValueError:
            return {}
        return {"from": when.date().isoformat() if self.DATE_ONLY else when.strftime("%Y-%m-%dT%H:%M:%S.000Z")}

    def amounts(self, record: dict, res: Resource) -> dict:
        for f in res.cents:
            v = record.get(f)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                record[f] = v / 100
        return record

    def total(self, body: dict) -> int | None:
        return None

    async def test(self, config: dict, secrets: dict) -> str:
        first = self.chosen(config)[0]
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, event_hooks={"request": [httpx_guard]}) as http:
                r = await http.get(self.BASE + first.path, headers=self.headers(secrets), params={**self.PER_PAGE})
                r.raise_for_status()
        except UnsafeURL as e:
            raise ConnectorError(str(e)) from None
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                raise ConnectorError(f"{self.title} didn't accept that secret key. Copy it again from "
                                     "Settings → API keys (the secret key, not the public one).") from None
            raise ConnectorError(f"{self.title} returned an error ({e.response.status_code}).") from None
        except httpx.HTTPError:
            raise ConnectorError(f"Couldn't reach {self.title}. Try again in a minute.") from None
        n = self.total(r.json())
        names = ", ".join(r.title.lower() for r in self.chosen(config))
        found = f" It has {n:,} {first.title.lower()}." if n is not None else ""
        return f"Connected to {self.title}.{found} pamoq will bring in: {names}."

    async def sync(self, ctx: SyncContext, config: dict, secrets: dict) -> list[SyncedTable]:
        name = config.get("_name") or self.title
        headers = self.headers(secrets)
        now = dt.datetime.now(dt.UTC)
        # The same incremental machinery as JSON APIs: merge by id, newest cursor remembered per table
        inc_config = {"incremental": {"cursor_field": self.CURSOR, "primary_key": "id", "param": None}}
        plans = {}
        for res in self.chosen(config):
            table = f"{ctx.table_prefix}_{res.slug}"
            disposition, key, _ = incremental_plan(ctx, inc_config, table, now)
            cursor = ctx.state.get("tables", {}).get(table, {}).get("cursor")
            since = self.since_param(cursor) if disposition == "merge" and res.since else {}
            plans[table] = (res, disposition, key, since)
        await prepare_merge(ctx, [(p[1],) for p in plans.values()])

        def make(table: str, res: Resource, disposition: str, key: str, since: dict):
            @dlt.resource(name=table, write_disposition=disposition, primary_key=key)
            def records():
                client = RESTClient(base_url=self.BASE, headers=headers, session=GuardedSession(),
                                    data_selector="data",
                                    paginator=PageNumberPaginator(base_page=1, page_param="page",
                                                                  total_path=self.TOTAL_PAGES))
                for i, page in enumerate(client.paginate(res.path, method="GET", params={**self.PER_PAGE, **since})):
                    if i >= MAX_PAGES:
                        break
                    yield [self.amounts(dict(r), res) for r in page if isinstance(r, dict)]
            return records

        pipeline = dlt_pipeline(ctx)
        try:
            await asyncio.to_thread(pipeline.run, [make(t, *p) for t, p in plans.items()])
        except Exception as e:
            cause = e
            while cause is not None and not isinstance(cause, (UnsafeURL, requests.RequestException)):
                cause = cause.__cause__ or cause.__context__
            if isinstance(cause, requests.HTTPError) and cause.response is not None:
                if cause.response.status_code in (401, 403):
                    raise ConnectorError(f"{self.title} refused the secret key ({cause.response.status_code}). "
                                         "It may have been rolled: paste the new one.") from None
                raise ConnectorError(f"{self.title} returned an error ({cause.response.status_code}).") from None
            if cause is not None:
                raise ConnectorError(f"Couldn't reach {self.title}. pamoq will try again.") from None
            raise
        await remember_cursors(ctx, inc_config, {t: p[1] for t, p in plans.items()}, now)
        titles = {t: f"{name} · {p[0].title}" for t, p in plans.items()}
        return [SyncedTable(t, titles.get(t, t)) for t in loaded_tables(pipeline, ctx.table_prefix)]


class Paystack(PaymentApi):
    kind = "paystack"
    title = "Paystack"
    description = ("Payments, customers and refunds from Paystack (Nigeria, Ghana, Kenya, South Africa, "
                   "Côte d'Ivoire). Read-only: pamoq only fetches.")
    BASE = "https://api.paystack.co"
    KEY = re.compile(r"^sk_(live|test)_[A-Za-z0-9]{20,}$")
    KEY_HINT = "sk_live_…"
    PER_PAGE: ClassVar[dict] = {"perPage": 100}
    TOTAL_PAGES = "meta.pageCount"
    CURSOR = "createdAt"
    RESOURCES = (
        Resource("transactions", "/transaction", "Transactions", True, ("amount", "fees", "requested_amount")),
        Resource("customers", "/customer", "Customers", True),
        Resource("refunds", "/refund", "Refunds", True, ("amount", "deducted_amount")),
        Resource("settlements", "/settlement", "Settlements", False,
                 ("total_amount", "effective_amount", "total_fees", "total_processed")),
        Resource("transfers", "/transfer", "Transfers (payouts)", False, ("amount",)),
        Resource("disputes", "/dispute", "Disputes", False, ("refund_amount",)),
        Resource("subscriptions", "/subscription", "Subscriptions", False, ("amount",)),
    )

    def key_problem(self, key: str) -> str:
        if key.startswith("pk_"):
            return "That's the public key. pamoq needs the secret key (starting sk_live_ or sk_test_)."
        return "That doesn't look like a Paystack secret key. It starts with sk_live_ (or sk_test_ for test data)."

    def total(self, body: dict) -> int | None:
        return (body.get("meta") or {}).get("total")


class Flutterwave(PaymentApi):
    kind = "flutterwave"
    title = "Flutterwave"
    description = ("Transactions, refunds and payouts from Flutterwave, across African currencies. "
                   "Read-only: pamoq only fetches.")
    BASE = "https://api.flutterwave.com/v3"
    KEY = re.compile(r"^FLWSECK(_TEST)?-[A-Za-z0-9]{16,}(-X)?$")
    KEY_HINT = "FLWSECK-…"
    TOTAL_PAGES = "meta.page_info.total_pages"
    DATE_ONLY = True
    RESOURCES = (
        Resource("transactions", "/transactions", "Transactions", True),
        Resource("refunds", "/refunds", "Refunds", True),
        Resource("transfers", "/transfers", "Transfers (payouts)", False),
        Resource("settlements", "/settlements", "Settlements", False),
        Resource("subscriptions", "/subscriptions", "Subscriptions", False),
    )

    def key_problem(self, key: str) -> str:
        if key.startswith("FLWPUBK"):
            return "That's the public key. pamoq needs the secret key (starting FLWSECK-)."
        return "That doesn't look like a Flutterwave secret key. It starts with FLWSECK- (or FLWSECK_TEST- for test data)."

    def total(self, body: dict) -> int | None:
        return ((body.get("meta") or {}).get("page_info") or {}).get("total")
