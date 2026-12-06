"""Read pamoq diagnostics from the server with its configured Postgres credentials."""

import argparse
import asyncio
import json
from typing import get_args
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from pamoq.config import get_settings
from pamoq.diagnostics import RETENTION, Category, Level


async def show(args: argparse.Namespace) -> None:
    clauses = [f"created_at > {RETENTION}", "created_at >= now() - %s * interval '1 hour'"]
    params = [args.hours]
    for key, value in (("category", args.category), ("level", args.level),
                       ("tenant_id", args.workspace), ("reference", args.reference),
                       ("resource_id", args.resource)):
        if value is not None:
            clauses.append(f"{key} = %s")
            params.append(value)
    params.append(args.limit)
    async with await psycopg.AsyncConnection.connect(get_settings().app_database_url, row_factory=dict_row) as conn:
        rows = await conn.execute(
            """SELECT created_at, tenant_id AS workspace_id, reference, level, category, event,
                      operation, status_code, elapsed_ms, resource_id, affected_count
               FROM workspace_logs WHERE """ + " AND ".join(clauses) +
            " ORDER BY id DESC LIMIT %s", params)
        async for entry in rows:
            print(json.dumps({key: value for key, value in entry.items() if value is not None}, default=str))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--category", choices=get_args(Category))
    parser.add_argument("--level", choices=get_args(Level))
    parser.add_argument("--workspace", type=UUID, help="Workspace UUID")
    parser.add_argument("--reference", type=UUID, help="Reference shown beside an error")
    parser.add_argument("--resource", type=UUID, help="Connection or dataset UUID")
    parser.add_argument("--hours", type=int, default=720, choices=range(1, 721), metavar="1–720")
    parser.add_argument("--limit", type=int, default=100, choices=range(1, 1001), metavar="1–1000")
    asyncio.run(show(parser.parse_args()))


if __name__ == "__main__":
    main()
