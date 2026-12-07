"""Tenant-scoped diagnostics. Only controlled event codes and operational fields are stored."""

import asyncio
import logging
import time
from typing import Any, Literal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from pamoq.deps import Services

log = logging.getLogger(__name__)

Category = Literal["data", "connection", "build", "team", "session", "analysis", "settings", "frontend"]
Level = Literal["info", "warning", "error"]
REFERENCE_HEADER = "X-Pamoq-Reference"
RETENTION = "now() - interval '30 days'"


async def record(svc: Services, tenant_id: UUID, category: Category, level: Level, event: str, *,
                 reference: UUID | None = None, operation: str | None = None,
                 status_code: int | None = None, elapsed_ms: int | None = None,
                 resource_id: UUID | None = None, affected_count: int | None = None,
                 details: dict[str, Any] | None = None) -> UUID:
    reference = reference or uuid4()
    try:
        # A diagnostics failure should not prevent the user's operation from completing.
        async with asyncio.timeout(0.5), svc.app_db.connection() as conn:
            await conn.execute(
                """INSERT INTO workspace_logs
                   (tenant_id, reference, level, category, event, operation, status_code,
                    elapsed_ms, resource_id, affected_count, details)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (tenant_id, reference, level, category, event, operation, status_code,
                 elapsed_ms, resource_id, affected_count, Jsonb(details) if details else None),
            )
    except Exception as exc:  # noqa: BLE001 — keep the request or cleanup loop running
        log.warning("diagnostics write failed ref=%s category=%s event=%s type=%s",
                    reference, category, event, type(exc).__name__)
    return reference


async def mark_card_failures(svc: Services, tenant_id: UUID, cards: list[dict], *,
                             resource_id: UUID | None = None) -> None:
    failed = [card for card in cards if card.get("error")]
    if failed:
        reference = await record(svc, tenant_id, "analysis", "error", "chart_queries_failed",
                                 resource_id=resource_id, affected_count=len(failed))
        for card in failed:
            card["reference"] = str(reference)


async def purge(svc: Services) -> int:
    async with svc.app_db.connection() as conn:
        result = await conn.execute(f"DELETE FROM workspace_logs WHERE created_at <= {RETENTION}")
        await conn.execute("DELETE FROM diagnostic_reports WHERE expires_at <= now()")
        return result.rowcount


async def maintain(svc: Services) -> None:
    # The API runs cleanup even when syncs are delegated to a separate worker.
    while True:
        try:
            await purge(svc)
        except Exception as exc:  # noqa: BLE001 — keep the request or cleanup loop running
            log.warning("diagnostics cleanup failed type=%s", type(exc).__name__)
        await asyncio.sleep(3600)


def category_for(template: str) -> Category | None:
    parts = template.strip("/").split("/")
    first = parts[0]
    if first == "diagnostics":
        return None
    if first in {"auth", "account"}:
        return "session"
    if first == "workspace" and len(parts) > 1:
        if parts[1] in {"team", "invitations", "members"}:
            return "team"
        if parts[1] == "active":
            return "session"
    if first in {"connections", "connectors", "google"}:
        return "connection"
    if first in {"workspace", "models"}:
        return "settings"
    if first in {"questions", "across", "sql", "links", "schema"}:
        return "analysis"
    if first == "datasets":
        if {"rebuild", "dashboard", "layout"}.intersection(parts):
            return "build"
        if {"ask", "questions", "suggestions", "sql"}.intersection(parts):
            return "analysis"
        return "data"
    return None


class DiagnosticsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        reference = uuid4()
        started = time.monotonic()
        request.state.diagnostic_reference = reference
        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001 — keep the request or cleanup loop running
            log.error("unhandled request ref=%s type=%s", reference, type(exc).__name__)
            response = JSONResponse({"detail": "Something went wrong on our side. Please try again."},
                                    status_code=500, headers={"Cache-Control": "no-store"})

        route = getattr(request.scope.get("route"), "path", "")
        category = category_for(route)
        if category is None:
            return response

        status = response.status_code
        tenant_id = getattr(request.state, "diagnostic_tenant", None)
        failed_redirect = getattr(request.state, "diagnostic_redirect_failed", False)
        write = request.method in {"POST", "PUT", "PATCH", "DELETE"}
        session_created = getattr(request.state, "diagnostic_session_created", False)
        if status >= 400 or failed_redirect or session_created or (write and tenant_id):
            level: Level = "error" if status >= 500 else "warning" if status >= 400 or failed_redirect else "info"
            event = "sign_in_failed" if failed_redirect else "session_started" if session_created else (
                "request_failed" if status >= 400 else "request_completed")
            operation = f"{request.method} {route}"
            if tenant_id:
                await record(request.app.state.services, tenant_id, category, level, event,
                             reference=reference, operation=operation, status_code=status,
                             elapsed_ms=round((time.monotonic() - started) * 1000))
            else:
                # Before authentication there is no verified workspace to attach a log to.
                log.log(logging.ERROR if level == "error" else logging.WARNING,
                        "unscoped request ref=%s operation=%s status=%s", reference, operation, status)
            response.headers[REFERENCE_HEADER] = str(reference)
        return response
