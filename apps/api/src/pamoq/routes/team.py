"""Workspace membership and invitations tied to a signed-in email address."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request
from pydantic import BaseModel, field_validator

from pamoq import email_signin
from pamoq.deps import Services, current_user, services, workspace_owner
from pamoq.diagnostics import record
from pamoq.guard import limiter
from pamoq.routes.auth import normalise_email
from pamoq.security import hash_token

router = APIRouter(prefix="/workspace", tags=["workspace"])
Svc = Annotated[Services, Depends(services)]
User = Annotated[dict, Depends(current_user)]
Owner = Annotated[dict, Depends(workspace_owner)]


class Selection(BaseModel):
    workspace_id: uuid.UUID


class Invitation(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, email: str) -> str:
        return normalise_email(email)


@router.put("/active", status_code=204)
async def switch_workspace(body: Selection, svc: Svc, user: User,
                           pamoq_session: str = Cookie()) -> None:
    async with svc.app_db.connection() as conn:
        row = await (await conn.execute(
            """UPDATE sessions s SET active_tenant_id = CASE WHEN %s = %s THEN NULL ELSE %s END
               WHERE s.token_hash = %s AND s.user_id = %s AND s.expires_at > now()
                 AND (%s = %s OR EXISTS (
                   SELECT 1 FROM workspace_members WHERE tenant_id = %s AND user_id = %s
                 ))
               RETURNING s.user_id""",
            (body.workspace_id, user["home_tenant_id"], body.workspace_id,
             hash_token(pamoq_session), user["id"], body.workspace_id, user["home_tenant_id"],
             body.workspace_id, user["id"]),
        )).fetchone()
    if not row:
        raise HTTPException(404, "Workspace not found.")


@router.get("/team")
async def team(svc: Svc, user: User) -> dict:
    async with svc.app_db.connection() as conn:
        members = await (await conn.execute(
            """SELECT u.id, u.name, u.email, u.tenant_id = %s AS owned FROM users u
               WHERE u.tenant_id = %s OR EXISTS (
                 SELECT 1 FROM workspace_members WHERE tenant_id = %s AND user_id = u.id
               )
               ORDER BY owned DESC, lower(u.name), u.id""",
            (user["tenant_id"], user["tenant_id"], user["tenant_id"]),
        )).fetchall()
        incoming = await (await conn.execute(
            """SELECT i.id, t.name AS workspace, i.expires_at FROM workspace_invitations i
               JOIN tenants t ON t.id = i.tenant_id
               WHERE i.email = %s AND i.expires_at > now() ORDER BY i.expires_at""",
            (user["email"],),
        )).fetchall()
        sent = []
        if user["tenant_id"] == user["home_tenant_id"]:
            sent = await (await conn.execute(
                """SELECT id, email, expires_at FROM workspace_invitations
                   WHERE tenant_id = %s AND expires_at > now() ORDER BY expires_at""",
                (user["tenant_id"],),
            )).fetchall()
    return {"members": members, "incoming": incoming, "sent": sent}


@router.post("/invitations", status_code=201)
async def invite(body: Invitation, svc: Svc, user: Owner) -> dict:
    limiter.check(f"workspace-invite:{user['id']}", 20, 3600)
    tenant_id = user["tenant_id"]
    async with svc.app_db.connection() as conn, conn.transaction():
        await conn.execute("SELECT id FROM tenants WHERE id = %s FOR UPDATE", (tenant_id,))
        existing = await (await conn.execute(
            """SELECT 1 FROM users u WHERE u.email = %s AND (
                 u.tenant_id = %s OR EXISTS (
                   SELECT 1 FROM workspace_members WHERE tenant_id = %s AND user_id = u.id
                 )
               )""", (body.email, tenant_id, tenant_id),
        )).fetchone()
        if existing:
            raise HTTPException(409, "This person is already in the workspace.")
        invitation = await (await conn.execute(
            """INSERT INTO workspace_invitations (id, tenant_id, email, expires_at) VALUES (%s,%s,%s,%s)
               ON CONFLICT (tenant_id, email) DO UPDATE SET
                 id = CASE WHEN workspace_invitations.expires_at <= now() THEN excluded.id
                           ELSE workspace_invitations.id END,
                 expires_at = excluded.expires_at
               RETURNING id""",
            (uuid.uuid4(), tenant_id, body.email, datetime.now(UTC) + timedelta(days=7)),
        )).fetchone()
    url = f"{svc.settings.public_url.rstrip('/')}/app/invitations/{invitation['id']}"
    sent = False
    if email_signin.enabled(svc.settings):
        try:
            text, html = email_signin.invitation_email(url, user["name"], user["tenant_name"])
            await email_signin.send_message(
                svc.settings, body.email, f"Invitation to {user['tenant_name']} on pamoq",
                text, html,
            )
            sent = True
        except httpx.HTTPError:
            await record(svc, tenant_id, "team", "warning", "invite_email_failed")
    return {"email_sent": sent, "url": url}


@router.get("/invitations/{invitation_id}")
async def invitation_status(invitation_id: uuid.UUID, svc: Svc, user: User) -> dict:
    async with svc.app_db.connection() as conn:
        row = await (await conn.execute(
            """SELECT 'pending' AS status, t.id AS workspace_id, t.name AS workspace, i.expires_at
               FROM workspace_invitations i JOIN tenants t ON i.tenant_id = t.id
               WHERE i.id = %s AND i.email = %s AND i.expires_at > now()
               UNION ALL
               SELECT 'accepted', t.id, t.name, NULL
               FROM workspace_invitation_receipts r JOIN tenants t ON r.tenant_id = t.id
               WHERE r.id = %s AND r.user_id = %s""",
            (invitation_id, user["email"], invitation_id, user["id"]),
        )).fetchone()
    if not row:
        raise HTTPException(404, "Invitation not found or expired.")
    return row


@router.post("/invitations/{invitation_id}/accept", status_code=204)
async def accept(invitation_id: uuid.UUID, request: Request, svc: Svc, user: User) -> None:
    async with svc.app_db.connection() as conn, conn.transaction():
        row = await (await conn.execute(
            """SELECT t.id AS tenant_id FROM tenants t JOIN workspace_invitations i ON i.tenant_id = t.id
               WHERE i.id = %s AND i.email = %s AND i.expires_at > now() FOR UPDATE OF t""",
            (invitation_id, user["email"]),
        )).fetchone()
        if not row:
            raise HTTPException(404, "Invitation not found or expired.")
        accepted = await (await conn.execute(
            """DELETE FROM workspace_invitations WHERE id = %s AND email = %s AND expires_at > now()
               RETURNING tenant_id""", (invitation_id, user["email"]),
        )).fetchone()
        if not accepted:
            raise HTTPException(404, "Invitation not found or expired.")
        await conn.execute(
            "INSERT INTO workspace_members (tenant_id, user_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
            (accepted["tenant_id"], user["id"]),
        )
        await conn.execute(
            "INSERT INTO workspace_invitation_receipts (id, tenant_id, user_id) VALUES (%s,%s,%s)",
            (invitation_id, accepted["tenant_id"], user["id"]),
        )
    request.state.diagnostic_tenant = accepted["tenant_id"]


@router.delete("/invitations/{invitation_id}", status_code=204)
async def cancel(invitation_id: uuid.UUID, svc: Svc, user: User) -> None:
    async with svc.app_db.connection() as conn:
        removed = await conn.execute(
            """DELETE FROM workspace_invitations WHERE id = %s
               AND (email = %s OR (tenant_id = %s AND tenant_id = %s))""",
            (invitation_id, user["email"], user["tenant_id"], user["home_tenant_id"]),
        )
    if not removed.rowcount:
        raise HTTPException(404, "Invitation not found.")


@router.delete("/members/{member_id}", status_code=204)
async def remove_member(member_id: uuid.UUID, svc: Svc, user: Owner) -> None:
    async with svc.app_db.connection() as conn, conn.transaction():
        await conn.execute("SELECT id FROM tenants WHERE id = %s FOR UPDATE", (user["tenant_id"],))
        removed = await conn.execute(
            "DELETE FROM workspace_members WHERE tenant_id = %s AND user_id = %s",
            (user["tenant_id"], member_id),
        )
        if not removed.rowcount:
            raise HTTPException(404, "Workspace member not found.")
        await conn.execute("UPDATE sessions SET active_tenant_id = NULL WHERE active_tenant_id = %s AND user_id = %s",
                           (user["tenant_id"], member_id))
