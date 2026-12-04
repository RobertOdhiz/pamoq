"""Tenant provisioning: each customer gets their own warehouse schema and roles.

Isolation is enforced by Postgres, not by app code:
  t_<id>_loader  NOLOGIN  owns schema t_<id>; the api SET ROLEs to it when loading data
  t_<id>_reader  LOGIN    read-only, can only see schema t_<id>; the AI agent's queries use it
"""

import secrets
import uuid

from psycopg import AsyncConnection, sql
from psycopg.conninfo import conninfo_to_dict

from pamoq.config import Settings
from pamoq.security import Vault


def slug_for(tenant_id: uuid.UUID) -> str:
    return f"t_{tenant_id.hex[:12]}"


def loader_role(slug: str) -> str:
    return f"{slug}_loader"


def reader_role(slug: str) -> str:
    return f"{slug}_reader"


def staging_schema(slug: str) -> str:
    """Where incremental API loads stage rows before merging them (dlt's "<dataset>_staging")."""
    return f"{slug}_staging"


async def ensure_staging(conn: AsyncConnection, slug: str) -> None:
    """Created by the admin, owned by the loader (which may not create schemas itself); the reader
    gets no access, so staged rows never show up in questions or dashboards."""
    await conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {} AUTHORIZATION {}").format(
        sql.Identifier(staging_schema(slug)), sql.Identifier(loader_role(slug))))


async def create_warehouse_space(conn: AsyncConnection, slug: str, reader_password: str,
                                 warehouse_db: str) -> None:
    """Idempotent-ish: run once per tenant inside a transaction."""
    schema, loader, reader = sql.Identifier(slug), sql.Identifier(loader_role(slug)), \
        sql.Identifier(reader_role(slug))
    db = sql.Identifier(warehouse_db)
    statements = [
        sql.SQL("CREATE ROLE {} NOLOGIN").format(loader),
        sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(reader, sql.Literal(reader_password)),
        sql.SQL("CREATE SCHEMA {} AUTHORIZATION {}").format(schema, loader),
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, reader),
        sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema, reader),
        sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA {} GRANT SELECT ON TABLES TO {}")
        .format(loader, schema, reader),
        # Reader defaults: only its schema, read-only transactions, bounded query time
        sql.SQL("ALTER ROLE {} SET search_path = {}").format(reader, schema),
        sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(reader),
        sql.SQL("ALTER ROLE {} SET statement_timeout = '60s'").format(reader),
        sql.SQL("ALTER ROLE {} CONNECTION LIMIT 10").format(reader),
    ]
    async with conn.transaction():
        for stmt in statements:
            await conn.execute(stmt)


async def drop_warehouse_space(conn: AsyncConnection, slug: str) -> None:
    async with conn.transaction():
        await conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(slug)))
        await conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(staging_schema(slug))))
        for role in (reader_role(slug), loader_role(slug)):
            if await _role_exists(conn, role):
                await conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                await conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


async def _role_exists(conn: AsyncConnection, role: str) -> bool:
    cur = await conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
    return await cur.fetchone() is not None


async def create_tenant(app: AsyncConnection, warehouse: AsyncConnection, vault: Vault,
                        name: str, settings: Settings) -> dict:
    """Creates the tenant row and its warehouse space."""
    tenant_id = uuid.uuid4()
    slug = slug_for(tenant_id)
    password = secrets.token_urlsafe(24)
    warehouse_db = conninfo_to_dict(settings.warehouse_database_url)["dbname"]
    await create_warehouse_space(warehouse, slug, password, warehouse_db)
    try:
        cur = await app.execute(
            "INSERT INTO tenants (id, slug, name, ro_password_enc) VALUES (%s, %s, %s, %s) "
            "RETURNING *",
            (tenant_id, slug, name, vault.encrypt(password)),
        )
        return await cur.fetchone()
    except Exception:
        await drop_warehouse_space(warehouse, slug)  # don't leave orphaned roles behind
        raise

