"""Health checks for every service pamoq depends on."""

import asyncio

import httpx
import psycopg

from pamoq.config import Settings
from pamoq.model_providers import platform_connections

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


async def _model_available(base_url: str, key: str, model: str, transport) -> bool:
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport) as http:
            response = await http.get(
                f"{base_url.rstrip('/')}/models",
                headers={"Authorization": f"Bearer {key}"},
            )
        response.raise_for_status()
        return any(entry["id"] == model for entry in response.json().get("data", []))
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError):
        return False


async def check_llm(s: Settings, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    """Check availability without exposing platform provider details."""
    if s.llm_provider == "hosted":
        checks = await asyncio.gather(*(
            _model_available(c.url, c.key, c.model, transport) for c in platform_connections(s)
        ))
        ok = any(checks)
    else:
        key = s.llm_api_key.get_secret_value()
        ok = bool(key) and await _model_available(s.llm_base_url, key, s.llm_model, transport)
    return result(ok, "Platform AI is available and may respond slowly." if ok
                  else "Platform AI is temporarily unavailable.")


async def check_all(s: Settings) -> dict:
    names = ["app_db", "warehouse", "llm"]
    checks = await asyncio.gather(
        check_postgres(s.app_database_url),
        check_postgres(s.warehouse_database_url),
        check_llm(s),
    )
    services = dict(zip(names, checks, strict=True))
    return {"status": "ok" if all(c["ok"] for c in checks) else "degraded", "services": services}
