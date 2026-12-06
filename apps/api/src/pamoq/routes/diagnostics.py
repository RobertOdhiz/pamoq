"""Accept predefined browser issue codes from authenticated workspace sessions."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from pamoq.deps import Services, current_user, services
from pamoq.diagnostics import REFERENCE_HEADER, record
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
