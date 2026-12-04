"""Your rights over your data: see it, export it, delete it (access, portability, erasure)."""

import csv
import io
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from psycopg import sql
from pydantic import BaseModel, Field

from pamoq import ask, google_signin, sources, sqlguard, tenants
from pamoq.deps import SESSION_COOKIE, Services, current_user, load_tenant, services
from pamoq.guard import limiter, password_problems
from pamoq.legal import PRIVACY_VERSION, TERMS_VERSION
from pamoq.routes.datasets import _get_owned
from pamoq.security import hash_password, hash_token, verify_password

log = logging.getLogger(__name__)
router = APIRouter(tags=["account"])


@router.get("/account")
async def account(svc: Annotated[Services, Depends(services)],
                  user: Annotated[dict, Depends(current_user)]) -> dict:
    async with svc.app_db.connection() as conn:
        u = await (await conn.execute("SELECT * FROM users WHERE id = %s", (user["id"],))).fetchone()
    return {
        "name": u["name"], "email": u["email"], "country": u["country"],
        "created_at": u["created_at"],
        "consent": {"terms_version": u["terms_version"], "terms_accepted_at": u["terms_accepted_at"],
                    "privacy_version": u["privacy_version"],
                    "current_terms_version": TERMS_VERSION,
                    "current_privacy_version": PRIVACY_VERSION},
        "data_region": svc.settings.data_region,
        # Accounts made with Google have no password until they set one
        "password_auth_enabled": svc.settings.legacy_password_auth,
        "has_password": u["password_hash"] != google_signin.NO_PASSWORD,
        "google": bool(u.get("google_sub")),
    }


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)


@router.patch("/account")
async def update_profile(body: ProfileIn, svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> dict:
    async with svc.app_db.connection() as conn:
        await conn.execute("UPDATE users SET name = %s WHERE id = %s", (body.name.strip(), user["id"]))
    return await account(svc, user)


class PasswordIn(BaseModel):
    current: str = Field(default="", max_length=200)      # empty when setting a first password
    new: str = Field(min_length=1, max_length=200)


@router.post("/account/password", status_code=204)
async def change_password(body: PasswordIn,
                          svc: Annotated[Services, Depends(services)],
                          user: Annotated[dict, Depends(current_user)],
                          pamoq_session: str | None = Cookie(default=None)) -> None:
    """Checks the current password, applies the password policy, and signs out every other
    session (this one stays signed in)."""
    if not svc.settings.legacy_password_auth:
        raise HTTPException(404, "Password sign-in is disabled.")
    limiter.check(f"pwchange:{user['id']}", 5, 900)
    async with svc.app_db.connection() as conn:
        u = await (await conn.execute("SELECT * FROM users WHERE id = %s", (user["id"],))).fetchone()
        first = u["password_hash"] == google_signin.NO_PASSWORD      # a Google account adding a password
        if not first and not verify_password(u["password_hash"], body.current):
            raise HTTPException(400, "Your current password isn't right.")
        problems = password_problems(body.new, u["email"], u["name"])
        if problems:
            raise HTTPException(422, " ".join(problems))
        await conn.execute("UPDATE users SET password_hash = %s WHERE id = %s",
                           (hash_password(body.new), user["id"]))
        await conn.execute("DELETE FROM sessions WHERE user_id = %s AND token_hash <> %s",
                           (user["id"], hash_token(pamoq_session or "")))


@router.get("/account/export")
async def export_account(svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> Response:
    """Everything pamoq holds about you and your workspace, in one JSON file (no secrets).
    The rows of each dataset are exported separately as CSV."""
    async with svc.app_db.connection() as conn:
        def q(query, *args):
            return conn.execute(query, args)
        u = await (await q("SELECT id, email, name, country, created_at, terms_version, "
                           "terms_accepted_at, privacy_version FROM users WHERE id = %s",
                           user["id"])).fetchone()
        t = await (await q("SELECT name, timezone, created_at FROM tenants WHERE id = %s",
                           user["home_tenant_id"])).fetchone()
        conns = await (await q("SELECT id, kind, name, config, schedule, last_sync_at, created_at "
                               "FROM connections WHERE tenant_id = %s", user["home_tenant_id"])).fetchall()
        ds = await (await q("SELECT id, name, source, row_count, columns, created_at FROM datasets "
                            "WHERE tenant_id = %s", user["home_tenant_id"])).fetchall()
        qs = await (await q("SELECT question, summary, sql, created_at FROM questions "
                            "WHERE tenant_id = %s ORDER BY created_at", user["home_tenant_id"])).fetchall()
        sa = await (await q("SELECT label, client_email, created_at FROM google_service_accounts "
                            "WHERE tenant_id = %s", user["home_tenant_id"])).fetchall()
    payload = {
        "exported_at": datetime.now(UTC), "account": u, "workspace": t, "connections": conns,
        "google_service_accounts": sa, "datasets": ds, "questions": qs,
        "note": "Secrets (API keys, service-account keys, passwords) are never exported. "
                "Download each dataset's rows from its page or /datasets/<id>/export.csv.",
    }
    body = json.dumps(payload, default=str, indent=2)
    return Response(body, media_type="application/json", headers={
        "Content-Disposition": 'attachment; filename="pamoq-export.json"'})


def _ident(x: str) -> str:
    return '"' + x.replace('"', '""') + '"'


def _handle(tenant: dict, ds: dict) -> str:
    return f"{_ident(tenant['slug'])}.{_ident(ds['table_name'])}"


def _select_list(ds: dict) -> str:
    return ", ".join(f"{_ident(c['name'])} AS {_ident(c['name'])}" for c in ds["columns"])


async def _live_read(svc: Services, tenant: dict, ds: dict, query: str):
    try:
        return await (await sources.for_datasets(svc, tenant, [ds])).run(query)
    except sources.QueryError as e:
        raise HTTPException(502, f"Couldn't read from your database: {e}") from None


@router.get("/datasets/{dataset_id}/export.csv")
async def export_dataset(dataset_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> StreamingResponse:
    ds = await _get_owned(svc, user, dataset_id)
    tenant = await load_tenant(svc, user["tenant_id"])
    if ds.get("source") == "live":
        # Read from the person's database (up to the usual row limit); never stored by pamoq
        result = await _live_read(svc, tenant, ds, f"SELECT {_select_list(ds)} FROM {_handle(tenant, ds)} "
                                                   f"LIMIT {sqlguard.MAX_ROWS}")
    else:
        result = await ask.run_readonly(
            ask.reader_conninfo(svc.settings, svc.vault, tenant, timeout_ms=120_000),
            sql.SQL("SELECT {} FROM {}").format(
                sql.SQL(", ").join(sql.Identifier(c["name"]) for c in ds["columns"]),
                sql.Identifier(tenant["slug"], ds["table_name"])).as_string())
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([c["label"] for c in ds["columns"]])
    w.writerows(result.rows)
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in ds["name"])[:60] or "data"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="{safe}.csv"'})


@router.get("/datasets/{dataset_id}/rows")
async def dataset_rows(dataset_id: uuid.UUID, svc: Annotated[Services, Depends(services)],
                       user: Annotated[dict, Depends(current_user)],
                       limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> dict:
    """A page of the stored rows, read with the tenant's read-only role (always rolled back)."""
    ds = await _get_owned(svc, user, dataset_id)
    tenant = await load_tenant(svc, user["tenant_id"])
    if ds.get("source") == "live":
        total = await _live_read(svc, tenant, ds, f"SELECT COUNT(*) AS n FROM {_handle(tenant, ds)}")
        page = await _live_read(svc, tenant, ds, f"SELECT {_select_list(ds)} FROM {_handle(tenant, ds)} "
                                                 f"LIMIT {limit} OFFSET {offset}")
    else:
        conninfo = ask.reader_conninfo(svc.settings, svc.vault, tenant)
        table = sql.Identifier(tenant["slug"], ds["table_name"])
        cols = sql.SQL(", ").join(sql.Identifier(c["name"]) for c in ds["columns"])
        total = await ask.run_readonly(conninfo, sql.SQL("SELECT COUNT(*) FROM {}").format(table).as_string())
        page = await ask.run_readonly(conninfo, sql.SQL("SELECT {} FROM {} LIMIT {} OFFSET {}").format(
            cols, table, sql.Literal(limit), sql.Literal(offset)).as_string())
    named = {c["name"]: c for c in (ds.get("analysis") or {}).get("columns", [])}
    chosen = set(ds.get("analysis_columns") or [c["name"] for c in ds["columns"]])
    return {
        "total": total.rows[0][0], "offset": offset, "limit": limit,
        "columns": [{"name": c["name"], "label": named.get(c["name"], {}).get("display_name") or c["label"],
                     "type": c["type"], "analysed": c["name"] in chosen} for c in ds["columns"]],
        "rows": page.rows,
    }


class DeleteAccount(BaseModel):
    confirm_email: str


@router.delete("/account", status_code=204)
async def delete_account(body: DeleteAccount, response: Response,
                         svc: Annotated[Services, Depends(services)],
                         user: Annotated[dict, Depends(current_user)]) -> None:
    """Deletes the workspace and everything in it: data tables, roles, connections and their keys,
    dashboards, questions, sessions. Irreversible."""
    if body.confirm_email.strip().lower() != user["email"]:
        raise HTTPException(422, "Type your email address exactly to confirm.")
    tenant = await load_tenant(svc, user["home_tenant_id"])
    async with svc.warehouse.connection() as wh:
        await tenants.drop_warehouse_space(wh, tenant["slug"])
    async with svc.app_db.connection() as conn:
        await conn.execute("DELETE FROM tenants WHERE id = %s", (tenant["id"],))  # cascades
    response.delete_cookie(SESSION_COOKIE, path="/")
