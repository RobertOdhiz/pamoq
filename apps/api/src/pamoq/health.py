"""Health checks for every service pamoq depends on."""

import asyncio

import httpx
import psycopg

from pamoq.config import Settings
from pamoq.metabase import BootstrapState, MetabaseClient

TIMEOUT = 5.0


def result(ok: bool, detail: str, state: str | None = None) -> dict:
    return {"ok": ok, "state": state or ("ok" if ok else "down"), "detail": detail}


async def check_postgres(dsn: str) -> dict:
    try:
        async with await psycopg.AsyncConnection.connect(dsn, connect_timeout=TIMEOUT) as conn:
            cur = await conn.execute("select current_database(), version()")
            db, version = await cur.fetchone()
        return result(True, f"{db} on {version.split(' on ')[0]}")
    except psycopg.Error as e:
        return result(False, str(e).strip().splitlines()[0])


async def check_metabase(client: MetabaseClient, state: BootstrapState) -> dict:
    if not await client.is_healthy():
        return result(False, "Starting up (this takes a minute or two on first run)", "starting")
    if state.status == "configured":
        return result(True, state.detail)
    if state.status == "error":
        return result(False, state.detail, "error")
    return result(False, state.detail, "starting")


async def check_llm(s: Settings, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    """Works for any OpenAI-compatible endpoint (Ollama, OpenRouter)."""
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport) as http:
            r = await http.get(
                f"{s.llm_base_url.rstrip('/')}/models",
                headers={"Authorization": f"Bearer {s.llm_api_key.get_secret_value()}"},
            )
        r.raise_for_status()
        models = {m["id"] for m in r.json().get("data", [])}
    except (httpx.HTTPError, ValueError, KeyError) as e:
        return result(False, f"Cannot reach {s.llm_base_url}: {e.__class__.__name__}")
    if s.llm_model not in models:
        return result(False, f"Model '{s.llm_model}' not available. Try: ollama pull {s.llm_model}",
                      "error")
    return result(True, f"{s.llm_model} via {s.llm_base_url}")


async def check_all(s: Settings, mb: MetabaseClient, state: BootstrapState) -> dict:
    names = ["app_db", "warehouse", "metabase", "llm"]
    checks = await asyncio.gather(
        check_postgres(s.app_database_url),
        check_postgres(s.warehouse_database_url),
        check_metabase(mb, state),
        check_llm(s),
    )
    services = dict(zip(names, checks, strict=True))
    return {"status": "ok" if all(c["ok"] for c in checks) else "degraded", "services": services}
