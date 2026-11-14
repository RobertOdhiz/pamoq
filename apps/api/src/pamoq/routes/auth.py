"""Sign up, sign in, sign out. Session token lives in an httpOnly cookie."""

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import psycopg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator

from pamoq import tenants
from pamoq.deps import SESSION_COOKIE, Services, current_user, load_tenant, services
from pamoq.metabase import MetabaseError
from pamoq.security import hash_password, new_session_token, verify_password

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def normalise_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("Enter a valid email address")
        return v


class SignUp(Credentials):
    name: str = Field(min_length=1, max_length=100)
    workspace: str | None = Field(default=None, max_length=100)
    password: str = Field(min_length=8, max_length=200)


def me_payload(user: dict) -> dict:
    return {"id": str(user["id"]), "email": user["email"], "name": user["name"],
            "workspace": user["tenant_name"]}


async def start_session(svc: Services, response: Response, user_id) -> None:
    raw, token_hash = new_session_token()
    expires = datetime.now(UTC) + timedelta(days=svc.settings.session_days)
    async with svc.app_db.connection() as conn:
        await conn.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
            (token_hash, user_id, expires),
        )
    response.set_cookie(SESSION_COOKIE, raw, httponly=True, samesite="lax",
                        secure=svc.settings.cookie_secure, expires=expires, path="/")


async def register_in_metabase(svc: Services, tenant_id) -> None:
    """Best effort right after sign-up; retried automatically before the first upload."""
    try:
        tenant = await load_tenant(svc, tenant_id)
        await tenants.ensure_metabase(svc.app_db, svc.metabase, svc.vault, tenant, svc.settings)
    except (MetabaseError, Exception) as e:  # noqa: BLE001 - never fail sign-up over this
        log.warning("Metabase registration deferred for tenant %s: %s", tenant_id, e)


@router.post("/signup", status_code=201)
async def signup(body: SignUp, response: Response, background: BackgroundTasks,
                 svc: Annotated[Services, Depends(services)]) -> dict:
    async with svc.app_db.connection() as app, svc.warehouse.connection() as wh:
        cur = await app.execute("SELECT 1 FROM users WHERE email = %s", (body.email,))
        if await cur.fetchone():
            raise HTTPException(409, "An account with this email already exists. Try signing in")
        workspace = (body.workspace or "").strip() or f"{body.name.strip()}'s workspace"
        tenant = await tenants.create_tenant(app, wh, svc.vault, workspace, svc.settings)
        user_id = uuid.uuid4()
        try:
            await app.execute(
                "INSERT INTO users (id, tenant_id, email, name, password_hash) "
                "VALUES (%s, %s, %s, %s, %s)",
                (user_id, tenant["id"], body.email, body.name.strip(), hash_password(body.password)),
            )
        except psycopg.errors.UniqueViolation:
            await app.execute("DELETE FROM tenants WHERE id = %s", (tenant["id"],))
            await tenants.drop_warehouse_space(wh, tenant["slug"])
            raise HTTPException(409, "An account with this email already exists") from None
    await start_session(svc, response, user_id)
    background.add_task(register_in_metabase, svc, tenant["id"])
    return {"id": str(user_id), "email": body.email, "name": body.name.strip(),
            "workspace": workspace}


@router.post("/login")
async def login(body: Credentials, response: Response,
                svc: Annotated[Services, Depends(services)]) -> dict:
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "SELECT u.*, t.name AS tenant_name FROM users u JOIN tenants t ON t.id = u.tenant_id "
            "WHERE u.email = %s", (body.email,))
        user = await cur.fetchone()
    if not user or not verify_password(user["password_hash"], body.password):
        raise HTTPException(401, "Email or password is incorrect")
    await start_session(svc, response, user["id"])
    return me_payload(user)


@router.post("/logout", status_code=204)
async def logout(response: Response, svc: Annotated[Services, Depends(services)],
                 user: Annotated[dict, Depends(current_user)]) -> None:
    async with svc.app_db.connection() as conn:
        await conn.execute("DELETE FROM sessions WHERE user_id = %s AND expires_at > now()",
                           (user["id"],))
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me")
async def me(user: Annotated[dict, Depends(current_user)]) -> dict:
    return me_payload(user)
