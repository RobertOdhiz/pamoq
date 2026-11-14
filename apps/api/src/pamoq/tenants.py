"""Tenant provisioning: each customer gets their own warehouse schema, roles and Metabase connection.

Isolation is enforced by Postgres, not by app code:
  t_<id>_loader  NOLOGIN  owns schema t_<id>; the api SET ROLEs to it when loading data
  t_<id>_reader  LOGIN    read-only, can only see schema t_<id>; Metabase and the AI agent use it
"""

import secrets
import uuid

from psycopg import AsyncConnection, sql
from psycopg.conninfo import conninfo_to_dict
from psycopg_pool import AsyncConnectionPool

from pamoq.config import Settings
from pamoq.metabase import MetabaseClient
from pamoq.security import Vault


def slug_for(tenant_id: uuid.UUID) -> str:
    return f"t_{tenant_id.hex[:12]}"


def loader_role(slug: str) -> str:
    return f"{slug}_loader"


def reader_role(slug: str) -> str:
    return f"{slug}_reader"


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
        for role in (reader_role(slug), loader_role(slug)):
            if await _role_exists(conn, role):
                await conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                await conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


async def _role_exists(conn: AsyncConnection, role: str) -> bool:
    cur = await conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
    return await cur.fetchone() is not None


async def create_tenant(app: AsyncConnection, warehouse: AsyncConnection, vault: Vault,
                        name: str, settings: Settings) -> dict:
    """Creates the tenant row and its warehouse space. Metabase registration happens lazily
    (ensure_metabase) so sign-up works even while Metabase is still starting."""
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


async def ensure_metabase(pool: AsyncConnectionPool, mb: MetabaseClient, vault: Vault,
                          tenant: dict, settings: Settings) -> dict:
    """Registers the tenant's read-only connection and collection in Metabase, once."""
    if tenant["metabase_database_id"] and tenant["metabase_collection_id"]:
        return tenant
    wh = conninfo_to_dict(settings.warehouse_database_url)
    db_id = tenant["metabase_database_id"] or await mb.create_postgres_database(
        name=f"{tenant['name']} ({tenant['slug']})",
        host=wh.get("host", "localhost"), port=int(wh.get("port", 5432)), dbname=wh["dbname"],
        user=reader_role(tenant["slug"]), password=vault.decrypt(tenant["ro_password_enc"]),
        schema=tenant["slug"],
    )
    coll_id = tenant["metabase_collection_id"] or await mb.create_collection(
        f"{tenant['name']} ({tenant['slug']})")
    async with pool.connection() as conn:
        cur = await conn.execute(
            "UPDATE tenants SET metabase_database_id = %s, metabase_collection_id = %s "
            "WHERE id = %s RETURNING *",
            (db_id, coll_id, tenant["id"]),
        )
        return await cur.fetchone()
