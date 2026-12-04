"""Connect verified workspace API keys and select the model provider."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, SecretStr
from pydantic_ai import Agent, ToolOutput
from pydantic_ai.exceptions import ModelHTTPError

from pamoq.deps import Services, current_user, services, workspace_owner
from pamoq.model_providers import PROVIDERS, Connection, Provider

router = APIRouter(prefix="/workspace/models", tags=["models"])
Svc = Annotated[Services, Depends(services)]
User = Annotated[dict, Depends(current_user)]
Owner = Annotated[dict, Depends(workspace_owner)]


class Credentials(BaseModel):
    api_key: SecretStr


class Selection(BaseModel):
    provider: Provider | None


class Probe(BaseModel):
    value: int


async def verify(connection: Connection) -> None:
    try:
        async with asyncio.timeout(20):
            agent = Agent(connection.build(), output_type=ToolOutput(Probe), retries=0)
            result = await agent.run("Return the integer 7 in the value field.")
            if result.output.value != 7:
                raise ValueError("Unexpected test response")
    except ModelHTTPError as e:
        if e.status_code in {401, 403}:
            message = "The API key was rejected or lacks model access."
        elif e.status_code in {402, 429}:
            message = "The provider has reached a usage limit. Check your API quota or billing."
        else:
            message = "The provider could not complete the connection test."
        raise HTTPException(422, message) from None
    except Exception:  # noqa: BLE001 - upstream responses may include credential details
        raise HTTPException(422, "The provider could not complete the connection test.") from None


@router.get("")
async def list_models(svc: Svc, user: User) -> dict:
    async with svc.app_db.connection() as conn:
        rows = await (await conn.execute(
            """SELECT t.primary_model_provider, p.provider, p.verified_at FROM tenants t
               LEFT JOIN model_connections p ON p.tenant_id = t.id
               WHERE t.id = %s ORDER BY p.provider""", (user["tenant_id"],)
        )).fetchall()
    return {
        "primary": rows[0]["primary_model_provider"] if rows else None,
        "connections": [{"provider": row["provider"], "verified_at": row["verified_at"]}
                        for row in rows if row["provider"]],
    }


@router.put("/connections/{provider}")
async def connect(provider: Provider, body: Credentials, svc: Svc, user: Owner) -> dict:
    key = body.api_key.get_secret_value().strip()
    if not key or len(key) > 4096 or not key.isascii() or any(not 33 <= ord(c) <= 126 for c in key):
        raise HTTPException(422, "Enter a valid provider API key.")
    await verify(Connection(provider, key, PROVIDERS[provider][1]))
    tenant_id = user["tenant_id"]
    async with svc.app_db.connection() as conn, conn.transaction():
        await conn.execute("SELECT id FROM tenants WHERE id = %s FOR UPDATE", (tenant_id,))
        await conn.execute(
            """UPDATE tenants SET primary_model_provider = %s WHERE id = %s AND
               NOT EXISTS (SELECT 1 FROM model_connections WHERE tenant_id = %s)""",
            (provider, tenant_id, tenant_id),
        )
        await conn.execute(
            """INSERT INTO model_connections (tenant_id, provider, key_enc) VALUES (%s, %s, %s)
               ON CONFLICT (tenant_id, provider) DO UPDATE
               SET key_enc = excluded.key_enc, verified_at = now()""",
            (tenant_id, provider, svc.vault.encrypt(key)),
        )
    return await list_models(svc, user)


@router.put("/primary")
async def select(body: Selection, svc: Svc, user: Owner) -> dict:
    tenant_id = user["tenant_id"]
    async with svc.app_db.connection() as conn, conn.transaction():
        await conn.execute("SELECT id FROM tenants WHERE id = %s FOR UPDATE", (tenant_id,))
        if body.provider is not None:
            row = await (await conn.execute(
                "SELECT 1 FROM model_connections WHERE tenant_id = %s AND provider = %s",
                (tenant_id, body.provider),
            )).fetchone()
            if row is None:
                raise HTTPException(404, "Connect this provider first.")
        await conn.execute("UPDATE tenants SET primary_model_provider = %s WHERE id = %s",
                           (body.provider, tenant_id))
    return await list_models(svc, user)


@router.delete("/connections/{provider}")
async def disconnect(provider: Provider, svc: Svc, user: Owner) -> dict:
    tenant_id = user["tenant_id"]
    async with svc.app_db.connection() as conn, conn.transaction():
        await conn.execute("SELECT id FROM tenants WHERE id = %s FOR UPDATE", (tenant_id,))
        await conn.execute(
            "UPDATE tenants SET primary_model_provider = NULL WHERE id = %s AND primary_model_provider = %s",
            (tenant_id, provider),
        )
        await conn.execute("DELETE FROM model_connections WHERE tenant_id = %s AND provider = %s",
                           (tenant_id, provider))
    return await list_models(svc, user)
