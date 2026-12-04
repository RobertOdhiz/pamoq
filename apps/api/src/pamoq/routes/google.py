"""Google service accounts: pamoq's built-in one (if configured) plus each workspace's own."""

import json
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from pamoq import connectors, google
from pamoq.deps import Services, current_user, services, workspace_owner

router = APIRouter(prefix="/google/service-accounts", tags=["google"])
BUILTIN = "pamoq"


def builtin_key(svc: Services) -> dict | None:
    raw = svc.settings.google_service_account.get_secret_value().strip()
    if not raw:
        return None
    if not raw.startswith("{") and Path(raw).is_file():
        raw = Path(raw).read_text()
    try:
        return google.parse_key(raw)
    except google.GoogleError:
        return None


async def resolve_secrets(svc: Services, tenant_id, kind: str, config: dict,
                          secrets: dict) -> dict:
    """Adds the chosen service account's key for a Google Sheets connection, if it uses one."""
    choice = config.get("service_account")
    if kind != "google_sheets" or not choice:
        return secrets
    if choice == "pending":
        raise connectors.ConnectorError("Add a service account first, or choose “Anyone with the "
                                        "link can view”.")
    if choice == BUILTIN:
        key = builtin_key(svc)
    else:
        async with svc.app_db.connection() as conn:
            row = await (await conn.execute(
                "SELECT key_enc FROM google_service_accounts WHERE id = %s AND tenant_id = %s",
                (choice, tenant_id))).fetchone()
        key = json.loads(svc.vault.decrypt(row["key_enc"])) if row else None
    if not key:
        raise connectors.ConnectorError("The service account chosen for this sheet is no longer "
                                        "available. Pick another one or switch to a public link.")
    return {**secrets, "google_key": key}


@router.get("")
async def list_accounts(svc: Annotated[Services, Depends(services)],
                        user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    out = []
    if key := builtin_key(svc):
        out.append({"id": BUILTIN, "label": "pamoq", "client_email": key["client_email"],
                    "builtin": True, "used_by": []})
    async with svc.app_db.connection() as conn:
        rows = await (await conn.execute(
            "SELECT id, label, client_email FROM google_service_accounts WHERE tenant_id = %s "
            "ORDER BY created_at", (user["tenant_id"],))).fetchall()
        used = await (await conn.execute(
            "SELECT name, config->>'service_account' AS sa FROM connections WHERE tenant_id = %s "
            "AND kind = 'google_sheets'", (user["tenant_id"],))).fetchall()
    for r in rows:
        out.append({"id": str(r["id"]), "label": r["label"], "client_email": r["client_email"],
                    "builtin": False, "used_by": [u["name"] for u in used if u["sa"] == str(r["id"])]})
    if out and out[0]["builtin"]:
        out[0]["used_by"] = [u["name"] for u in used if u["sa"] == BUILTIN]
    return out


class NewAccount(BaseModel):
    key_json: str = Field(min_length=20, max_length=20_000)
    label: str | None = Field(default=None, max_length=80)


@router.post("", status_code=201)
async def add_account(body: NewAccount, svc: Annotated[Services, Depends(services)],
                      user: Annotated[dict, Depends(workspace_owner)]) -> dict:
    try:
        key = google.parse_key(body.key_json)
        await google.access_token(key)  # proves the key works before we store it
    except google.GoogleError as e:
        raise HTTPException(422, str(e)) from None
    label = (body.label or "").strip() or key.get("project_id") or key["client_email"].split("@")[0]
    async with svc.app_db.connection() as conn:
        exists = await (await conn.execute(
            "SELECT 1 FROM google_service_accounts WHERE tenant_id = %s AND client_email = %s",
            (user["tenant_id"], key["client_email"]))).fetchone()
        if exists:
            raise HTTPException(409, "This service account has already been added.")
        row = await (await conn.execute(
            "INSERT INTO google_service_accounts (id, tenant_id, label, client_email, key_enc) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id, label, client_email",
            (uuid.uuid4(), user["tenant_id"], label, key["client_email"],
             svc.vault.encrypt(json.dumps(key))))).fetchone()
    return {"id": str(row["id"]), "label": row["label"], "client_email": row["client_email"],
            "builtin": False, "used_by": []}


@router.delete("/{account_id}", status_code=204)
async def remove_account(account_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(workspace_owner)]) -> None:
    async with svc.app_db.connection() as conn:
        used = await (await conn.execute(
            "SELECT name FROM connections WHERE tenant_id = %s AND config->>'service_account' = %s",
            (user["tenant_id"], str(account_id)))).fetchall()
        if used:
            names = ", ".join(u["name"] for u in used)
            raise HTTPException(409, f"Still used by {names}. Switch those connections to another "
                                     "account first.")
        await conn.execute("DELETE FROM google_service_accounts WHERE id = %s AND tenant_id = %s",
                           (account_id, user["tenant_id"]))
