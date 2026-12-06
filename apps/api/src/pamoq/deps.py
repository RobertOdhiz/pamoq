"""Shared FastAPI dependencies."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Request
from psycopg_pool import AsyncConnectionPool

from pamoq.config import Settings, get_settings
from pamoq.security import Vault, hash_token
from pamoq.sync_queue import SyncQueue

SESSION_COOKIE = "pamoq_session"


@dataclass
class Services:
    settings: Settings
    app_db: AsyncConnectionPool
    warehouse: AsyncConnectionPool
    vault: Vault
    queue: "SyncQueue | None" = None


def services(request: Request) -> Services:
    return request.app.state.services


async def current_user(request: Request,
                       pamoq_session: str | None = Cookie(default=None)) -> dict:
    if not pamoq_session:
        raise HTTPException(401, "Please sign in")
    svc: Services = request.app.state.services
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            """SELECT u.id, u.email, u.name, u.tenant_id AS home_tenant_id, t.id AS tenant_id,
                      t.slug AS tenant_slug, t.name AS tenant_name
               FROM sessions s JOIN users u ON u.id = s.user_id
               LEFT JOIN workspace_members m ON m.user_id = u.id AND m.tenant_id = s.active_tenant_id
               JOIN tenants t ON t.id = COALESCE(m.tenant_id, u.tenant_id)
               WHERE s.token_hash = %s AND s.expires_at > now()""",
            (hash_token(pamoq_session),),
        )
        user = await cur.fetchone()
    if not user:
        raise HTTPException(401, "Your session has expired. Please sign in again")
    request.state.diagnostic_tenant = user["tenant_id"]
    expected = request.headers.get("X-Pamoq-Workspace")
    if expected and expected != str(user["tenant_id"]):
        raise HTTPException(409, "Your active workspace changed. Reload this page to continue.")
    return user


async def workspace_owner(user: Annotated[dict, Depends(current_user)]) -> dict:
    if user["tenant_id"] != user["home_tenant_id"]:
        raise HTTPException(403, "Only the workspace owner can make this change.")
    return user


async def load_tenant(svc: Services, tenant_id) -> dict:
    async with svc.app_db.connection() as conn:
        cur = await conn.execute("SELECT * FROM tenants WHERE id = %s", (tenant_id,))
        return await cur.fetchone()


__all__ = ["SESSION_COOKIE", "Services", "current_user", "get_settings", "load_tenant", "services"]
