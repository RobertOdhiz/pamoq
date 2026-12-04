"""Measures how often the AI answers correctly. Run inside the api container:

    docker compose exec api python -m pamoq.evals --email test@example.com --dataset "Sales 2025 v2"

Each case has a question and a ground-truth SQL query (with {t} for the table). A case passes when
the expected value (first cell of the ground-truth result) appears in the AI's result: numbers
within 1%, text case-insensitively. Use it to compare prompts and models (set LLM_MODEL).
"""

import argparse
import asyncio
import json
import time

import psycopg
from psycopg.rows import dict_row

from pamoq import agents, ask
from pamoq.config import get_settings
from pamoq.security import Vault

SALES_CASES = [
    ("What is the total revenue?", "SELECT SUM(revenue_usd) FROM {t}"),
    ("How many orders are there?", "SELECT COUNT(*) FROM {t}"),
    ("Which region had the highest revenue?",
     "SELECT region FROM {t} GROUP BY 1 ORDER BY SUM(revenue_usd) DESC LIMIT 1"),
    ("How many orders were returned?", "SELECT COUNT(*) FROM {t} WHERE returned = 'yes'"),
    ("What is the average number of units per order?", "SELECT AVG(units) FROM {t}"),
    ("What was the revenue in March 2025?",
     "SELECT SUM(revenue_usd) FROM {t} WHERE order_date >= '2025-03-01' AND order_date < '2025-04-01'"),
    ("Which product sold the most units?",
     "SELECT product FROM {t} GROUP BY 1 ORDER BY SUM(units) DESC LIMIT 1"),
    ("How many orders came from the North region?", "SELECT COUNT(*) FROM {t} WHERE region = 'North'"),
    ("What is the revenue from Enterprise products?",
     "SELECT SUM(revenue_usd) FROM {t} WHERE product = 'Enterprise'"),
    ("Which month had the lowest revenue?",
     ("SELECT to_char(date_trunc('month', order_date), 'YYYY-MM') FROM {t} GROUP BY 1 "
      "ORDER BY SUM(revenue_usd) LIMIT 1")),
    ("What is the largest single order by revenue?", "SELECT MAX(revenue_usd) FROM {t}"),
    ("How much revenue did the West region make from Pro products?",
     "SELECT SUM(revenue_usd) FROM {t} WHERE region = 'West' AND product = 'Pro'"),
]


def matches(expected, rows: list[list]) -> bool:
    cells = [c for r in rows for c in r]
    if isinstance(expected, (int, float)) or hasattr(expected, "as_integer_ratio"):
        e = float(expected)
        for c in cells:
            if isinstance(c, (int, float)) and abs(float(c) - e) <= max(abs(e) * 0.01, 0.01):
                return True
        return False
    e = str(expected).lower()
    return any(e in str(c).lower() for c in cells)


async def main(email: str, dataset_name: str, only: str | None = None) -> None:
    s = get_settings()
    vault = Vault(s.master_key.get_secret_value())
    with psycopg.connect(s.app_database_url, row_factory=dict_row) as conn:
        tenant = conn.execute("SELECT t.* FROM tenants t JOIN users u ON u.tenant_id = t.id "
                              "WHERE u.email = %s", (email,)).fetchone()
        ds = conn.execute("SELECT * FROM datasets WHERE tenant_id = %s AND name = %s",
                          (tenant["id"], dataset_name)).fetchone()
    conninfo = ask.reader_conninfo(s, vault, tenant)
    table = f'{tenant["slug"]}.{ds["table_name"]}'
    passed, total_s, report = 0, 0.0, []
    print(f"model={s.llm_model} mode={s.llm_output_mode} cases={len(SALES_CASES)}\n")
    cases = [c for c in SALES_CASES if not only or only.lower() in c[0].lower()]
    for question, truth_sql in cases:
        truth = await ask.run_readonly(conninfo, truth_sql.format(t=table))
        expected = truth.rows[0][0]
        t0 = time.perf_counter()
        try:
            out = await agents.answer(s, vault, tenant, [ds], question)
            ok, got, sql = matches(expected, out.result.rows), out.result.rows[:3], out.result.sql
        except agents.Failed:
            ok, got, sql = False, "FAILED", ""
        dt = time.perf_counter() - t0
        total_s += dt
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {dt:4.1f}s  {question}")
        if not ok:
            print(f"        expected {expected!r}, got {got}\n        sql: {' '.join(sql.split())}")
        report.append({"question": question, "ok": ok, "seconds": round(dt, 1)})
    n = len(cases)
    print(f"\n{passed}/{n} correct ({passed / n:.0%}), avg {total_s / n:.1f}s per question")
    print(json.dumps({"model": s.llm_model, "passed": passed, "total": n}))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--email", required=True)
    p.add_argument("--dataset", required=True)
    p.add_argument("--only", help="run only cases whose question contains this text")
    a = p.parse_args()
    asyncio.run(main(a.email, a.dataset, a.only))
