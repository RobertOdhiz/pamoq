"""Workspace settings: name and time zone (sync times are interpreted in it)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from pamoq import schedule, sync
from pamoq.deps import Services, current_user, load_tenant, services, workspace_owner

router = APIRouter(prefix="/workspace", tags=["workspace"])


def public(t: dict) -> dict:
    return {"name": t["name"], "timezone": t["timezone"]}


@router.get("")
async def get_workspace(svc: Annotated[Services, Depends(services)],
                        user: Annotated[dict, Depends(current_user)]) -> dict:
    return public(await load_tenant(svc, user["tenant_id"]))


@router.get("/timezones")
async def list_timezones(user: Annotated[dict, Depends(current_user)]) -> list[str]:
    return schedule.timezones()


class UpdateWorkspace(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    timezone: str | None = None

    @field_validator("name")
    @classmethod
    def nonblank_name(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Workspace name cannot be blank.")
        return value.strip() if value is not None else None


@router.patch("")
async def update_workspace(body: UpdateWorkspace, svc: Annotated[Services, Depends(services)],
                           user: Annotated[dict, Depends(workspace_owner)]) -> dict:
    tenant = await load_tenant(svc, user["tenant_id"])
    if body.timezone is not None:
        try:
            schedule.valid_timezone(body.timezone)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "UPDATE tenants SET name = COALESCE(%s, name), timezone = COALESCE(%s, timezone) "
            "WHERE id = %s RETURNING *",
            (body.name.strip() if body.name else None, body.timezone, tenant["id"]))
        tenant = await cur.fetchone()
        # "08:00" means 08:00 in the new zone: recompute every connection's next run
        cur = await conn.execute("SELECT * FROM connections WHERE tenant_id = %s", (tenant["id"],))
        for c in await cur.fetchall():
            await conn.execute("UPDATE connections SET next_sync_at = %s WHERE id = %s",
                               (sync.next_sync(c, tenant["timezone"], c["last_sync_at"]), c["id"]))
    return public(tenant)
