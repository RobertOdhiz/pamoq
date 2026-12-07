"""Accept predefined browser issue codes from authenticated workspace sessions."""

import hashlib
import re
import secrets
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from pamoq.deps import Services, current_user, services
from pamoq.diagnostics import REFERENCE_HEADER, record
from pamoq.email_signin import send_message
from pamoq.guard import limiter

router = APIRouter(prefix="/diagnostics")
Svc = Annotated[Services, Depends(services)]


class BrowserIssue(BaseModel):
    event: Literal["browser_error", "network_error"]
    area: Literal["data", "connection", "build", "team", "analysis", "settings", "frontend"]


@router.post("/browser", status_code=204)
async def browser_issue(body: BrowserIssue, svc: Svc,
                        user: Annotated[dict, Depends(current_user)]) -> Response:
    limiter.check(f"diagnostics:{user['id']}", 8, 60)
    reference = await record(svc, user["tenant_id"], body.area,
                             "warning" if body.event == "network_error" else "error", body.event)
    return Response(status_code=204, headers={REFERENCE_HEADER: str(reference)})


class IssueReport(BaseModel):
    reference: UUID


@router.post("/report")
async def report_issue(body: IssueReport, svc: Svc,
                       user: Annotated[dict, Depends(current_user)]) -> dict:
    limiter.check(f"diagnostics-report:{user['id']}", 3, 3600)
    async with svc.app_db.connection() as conn:
        exists = await (await conn.execute(
            "SELECT 1 FROM workspace_logs WHERE tenant_id = %s AND reference = %s "
            "AND created_at > now() - interval '30 days'",
            (user["tenant_id"], body.reference),
        )).fetchone()
    if not exists:
        raise HTTPException(404, "This error reference has expired or is no longer available.")
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    async with svc.app_db.connection() as conn:
        await conn.execute(
            "INSERT INTO diagnostic_reports (token_hash, tenant_id, reference, expires_at) "
            "VALUES (%s, %s, %s, now() + interval '7 days')",
            (token_hash, user["tenant_id"], body.reference),
        )
    url = f"{svc.settings.public_url.rstrip('/')}/issue/{token}"
    try:
        await send_message(
            svc.settings, "odhizrober254@gmail.com", "pamoq issue report",
            f"A user reported an issue in pamoq.\n\nOpen the read-only incident summary: {url}\n\n"
            "This private link expires in seven days and requires your pamoq sign-in.",
        )
    except Exception:
        async with svc.app_db.connection() as conn:
            await conn.execute("DELETE FROM diagnostic_reports WHERE token_hash = %s", (token_hash,))
        raise
    return {"sent": True}


@router.get("/issue/{token}")
async def issue_summary(token: str, svc: Svc,
                        user: Annotated[dict, Depends(current_user)]) -> dict:
    if user.get("email", "").casefold() != "odhizrober254@gmail.com":
        raise HTTPException(404, "Incident not found.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{40,60}", token):
        raise HTTPException(404, "Incident not found.")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    async with svc.app_db.connection() as conn:
        report = await (await conn.execute(
            "SELECT tenant_id, reference FROM diagnostic_reports WHERE token_hash = %s AND expires_at > now()",
            (token_hash,),
        )).fetchone()
        if not report or report["tenant_id"] != user["tenant_id"]:
            raise HTTPException(404, "Incident not found.")
        rows = await (await conn.execute(
            "SELECT created_at, level, category, event, operation, status_code, elapsed_ms, "
            "resource_id, affected_count, details FROM workspace_logs WHERE tenant_id = %s "
            "AND reference = %s AND created_at > now() - interval '30 days' ORDER BY id",
            (report["tenant_id"], report["reference"]),
        )).fetchall()
    if not rows:
        raise HTTPException(404, "Incident details have expired.")
    return {"reference": str(report["reference"]), "events": rows}
