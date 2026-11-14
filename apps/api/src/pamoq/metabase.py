"""Thin client for the Metabase REST API.

pamoq never modifies Metabase; everything goes through this API using an admin
service account that only the api service knows about.
"""

import asyncio
import logging
from dataclasses import dataclass, field

import httpx

from pamoq.config import Settings

log = logging.getLogger(__name__)


class MetabaseError(RuntimeError):
    pass


@dataclass
class BootstrapState:
    """Progress of the automatic Metabase setup, reported by /health."""

    status: str = "waiting"  # waiting | configured | error
    detail: str = "Waiting for Metabase to start"
    events: list[str] = field(default_factory=list)

    def set(self, status: str, detail: str) -> None:
        self.status, self.detail = status, detail
        self.events.append(detail)
        log.info("metabase bootstrap: %s - %s", status, detail)


class MetabaseClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.s = settings
        self._http = httpx.AsyncClient(
            base_url=settings.metabase_url, timeout=20.0, transport=transport
        )
        self._session: str | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    # --- unauthenticated -------------------------------------------------

    async def is_healthy(self) -> bool:
        try:
            r = await self._http.get("/api/health")
            return r.status_code == 200 and r.json().get("status") == "ok"
        except (httpx.HTTPError, ValueError):
            return False

    async def session_properties(self) -> dict:
        r = await self._http.get("/api/session/properties")
        r.raise_for_status()
        return r.json()

    # --- auth --------------------------------------------------------------

    async def login(self) -> str:
        r = await self._http.post(
            "/api/session",
            json={
                "username": self.s.metabase_admin_email,
                "password": self.s.metabase_admin_password.get_secret_value(),
            },
        )
        if r.status_code != 200:
            raise MetabaseError(f"Admin login failed ({r.status_code}): {r.text[:200]}")
        self._session = r.json()["id"]
        return self._session

    async def request(self, method: str, path: str, **kwargs) -> httpx.Response:
        """Authenticated request; logs in on first use and once more if the session expired."""
        if not self._session:
            await self.login()
        for attempt in (1, 2):
            r = await self._http.request(
                method, path, headers={"X-Metabase-Session": self._session}, **kwargs
            )
            if r.status_code == 401 and attempt == 1:
                await self.login()
                continue
            return r
        return r

    async def put_setting(self, key: str, value) -> bool:
        r = await self.request("PUT", f"/api/setting/{key}", json={"value": value})
        return r.status_code in (200, 204)

    # --- first-run setup -----------------------------------------------------

    async def ensure_setup(self) -> str:
        """Idempotent: create the admin account on a fresh Metabase, then apply pamoq settings."""
        props = await self.session_properties()
        created = False
        if not props.get("has-user-setup"):
            token = props.get("setup-token")
            if not token:
                raise MetabaseError("Metabase is not set up but returned no setup token")
            r = await self._http.post(
                "/api/setup",
                json={
                    "token": token,
                    "user": {
                        "first_name": "pamoq",
                        "last_name": "service",
                        "email": self.s.metabase_admin_email,
                        "password": self.s.metabase_admin_password.get_secret_value(),
                        "site_name": self.s.metabase_site_name,
                    },
                    "prefs": {
                        "site_name": self.s.metabase_site_name,
                        "site_locale": "en",
                        "allow_tracking": False,
                    },
                },
            )
            if r.status_code != 200:
                raise MetabaseError(f"Setup failed ({r.status_code}): {r.text[:200]}")
            created = True

        await self.login()

        # Static embedding is free in Metabase OSS. The setting was renamed in newer
        # versions, so try the current name first and fall back to the legacy one.
        if not (await self.put_setting("enable-embedding-static", True)
                or await self.put_setting("enable-embedding", True)):
            raise MetabaseError("Could not enable static embedding")
        if not await self.put_setting(
            "embedding-secret-key", self.s.metabase_embedding_secret.get_secret_value()
        ):
            raise MetabaseError("Could not set the embedding secret")
        await self.put_setting("anon-tracking-enabled", False)

        return "Admin account created and embedding enabled" if created else (
            "Already set up; settings verified"
        )

    # --- tenant resources --------------------------------------------------------

    async def _json(self, method: str, path: str, ok=(200, 202, 204), **kwargs):
        r = await self.request(method, path, **kwargs)
        if r.status_code not in ok:
            raise MetabaseError(f"{method} {path} failed ({r.status_code}): {r.text[:300]}")
        return r.json() if r.content else None

    async def create_postgres_database(self, *, name: str, host: str, port: int, dbname: str,
                                       user: str, password: str, schema: str) -> int:
        body = {
            "engine": "postgres",
            "name": name,
            "details": {
                "host": host, "port": port, "dbname": dbname, "user": user, "password": password,
                "ssl": False,
                "schema-filters-type": "inclusion", "schema-filters-patterns": schema,
            },
            "is_full_sync": True,
            "is_on_demand": False,
            "auto_run_queries": True,
        }
        return (await self._json("POST", "/api/database", json=body))["id"]

    async def create_collection(self, name: str) -> int:
        return (await self._json("POST", "/api/collection", json={"name": name}))["id"]

    async def sync_schema(self, database_id: int) -> None:
        await self._json("POST", f"/api/database/{database_id}/sync_schema")

    async def list_tables(self, database_id: int) -> list[dict]:
        db = await self._json("GET", f"/api/database/{database_id}", params={"include": "tables"})
        return db.get("tables", [])

    async def create_native_card(self, *, database_id: int, collection_id: int, name: str,
                                 display: str, sql: str, settings: dict) -> int:
        body = {
            "name": name, "display": display, "collection_id": collection_id,
            "visualization_settings": settings,
            "dataset_query": {"type": "native", "database": database_id,
                              "native": {"query": sql}},
        }
        return (await self._json("POST", "/api/card", json=body))["id"]

    async def create_dashboard(self, *, name: str, collection_id: int, description: str = "",
                               cards: list[dict]) -> int:
        """cards: [{card_id, row, col, size_x, size_y}]"""
        dash = await self._json("POST", "/api/dashboard",
                                json={"name": name, "collection_id": collection_id,
                                      "description": description})
        dashcards = [{"id": -(i + 1), **c} for i, c in enumerate(cards)]
        await self._json("PUT", f"/api/dashboard/{dash['id']}", json={"dashcards": dashcards})
        return dash["id"]

    async def append_to_dashboard(self, dashboard_id: int, card_id: int,
                                  size: tuple[int, int]) -> None:
        """Adds a card below the existing ones, keeping everything already there."""
        dash = await self._json("GET", f"/api/dashboard/{dashboard_id}")
        keep = ("id", "card_id", "row", "col", "size_x", "size_y", "series",
                "parameter_mappings", "visualization_settings", "dashboard_tab_id")
        existing = [{k: dc[k] for k in keep if k in dc} for dc in dash.get("dashcards", [])]
        bottom = max((dc["row"] + dc["size_y"] for dc in existing), default=0)
        new = {"id": -1, "card_id": card_id, "row": bottom, "col": 0,
               "size_x": size[0], "size_y": size[1]}
        await self._json("PUT", f"/api/dashboard/{dashboard_id}",
                         json={"dashcards": [*existing, new]})

    async def enable_dashboard_embedding(self, dashboard_id: int) -> None:
        await self._json("PUT", f"/api/dashboard/{dashboard_id}",
                         json={"enable_embedding": True, "embedding_params": {}})


async def bootstrap(client: MetabaseClient, state: BootstrapState, *, wait_seconds: int = 600,
                    poll: float = 5.0) -> None:
    """Wait for Metabase to come up (it takes a minute or two), then run setup."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + wait_seconds
    while not await client.is_healthy():
        if loop.time() > deadline:
            state.set("error", f"Metabase did not become healthy within {wait_seconds}s")
            return
        await asyncio.sleep(poll)
    state.set("waiting", "Metabase is up; running setup")
    try:
        state.set("configured", await client.ensure_setup())
    except (MetabaseError, httpx.HTTPError) as e:
        state.set("error", str(e))
