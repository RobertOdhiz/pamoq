"""Find how datasets in a workspace relate, from their values.

Two columns are linked when their values overlap, not when their names look alike:
  key     the same records in both (order_no ↔ order_id). At least one side is (nearly) unique, so a
          join can't multiply rows. Safe to join row to row once a person confirms it.
  shared  the same groupings (branch ↔ branch, product ↔ product). Used to compare datasets side by
          side, never to join raw rows.

Values are compared as trimmed lower-case text, and for codes also by their digits only, so
"ADLZ1390" can meet "1390". Every candidate shows its evidence (how many values match); the AI writes
a plain description and flags doubtful ones; only a person's confirmation lets questions join on it.
"""

import itertools
import logging
import re
import uuid
from dataclasses import dataclass

from psycopg import sql
from pydantic import BaseModel, Field

from pamoq import ask
from pamoq.config import Settings

log = logging.getLogger(__name__)

MAX_VALUES = 20000          # distinct values read per column
KEY_UNIQUE = 0.9            # distinct/filled ratio for "one row per value"
KEY_MATCH = 0.6             # share of the smaller side found on the other side
SHARED_MATCH = 0.5
SHARED_MAX_DISTINCT = 200   # groupings, not free text
MIN_MATCHED = 5
LINKABLE_ROLES = {"identifier", "category", "contact", None}
NORMALISE_SQL = {
    "text": "lower(btrim({c}::text))",
    "digits": "ltrim(regexp_replace({c}::text, '\\D', '', 'g'), '0')",
}


@dataclass
class ColumnValues:
    dataset_id: str
    dataset_name: str
    table: str
    column: str
    label: str
    role: str | None
    filled: int
    text: set[str]
    digits: set[str]
    distinct: int | None = None

    @property
    def unique(self) -> bool:
        return self.filled > 0 and (self.distinct if self.distinct is not None else len(self.text)) / self.filled >= KEY_UNIQUE


@dataclass
class Candidate:
    left: ColumnValues
    right: ColumnValues
    kind: str
    normalise: str
    match_pct: float
    matched: int
    description: str = ""
    plausible: bool = True


def _digits(v: str) -> str:
    return re.sub(r"\D", "", v).lstrip("0")


async def read_columns(conn, schema: str, ds: dict) -> list[ColumnValues]:
    roles = {c["name"]: c.get("role") for c in (ds.get("analysis") or {}).get("columns", [])}
    out = []
    t = sql.Identifier(schema, ds["table_name"])
    for col in ds["columns"]:
        role = roles.get(col["name"])
        if col["type"] not in ("text", "integer") or role not in LINKABLE_ROLES:
            continue
        if col["type"] == "integer" and role != "identifier" and not (
                role is None and re.search(r"(^|_)(id|no|code|number|ref)($|_)", col["name"])):
            continue                     # whole numbers are counts or amounts unless they're IDs
        c = sql.Identifier(col["name"])
        cur = await conn.execute(sql.SQL(
            "SELECT lower(btrim({c}::text)) AS v FROM {t} WHERE {c} IS NOT NULL AND btrim({c}::text) <> '' "
            "GROUP BY 1 LIMIT {n}").format(c=c, t=t, n=sql.Literal(MAX_VALUES)))
        values = {r["v"] for r in await cur.fetchall()}
        filled = (await (await conn.execute(sql.SQL(
            "SELECT COUNT({c}) AS n FROM {t}").format(c=c, t=t))).fetchone())["n"]
        if not values:
            continue
        out.append(ColumnValues(str(ds["id"]), ds["name"], ds["table_name"], col["name"], col["label"], role,
                                filled, values, {d for d in map(_digits, values) if len(d) >= 3}))
    return out


async def read_live_columns(source, ds: dict) -> list[ColumnValues]:
    """Read comparable values and full cardinality from one live source, without copying rows."""
    roles = {c["name"]: c.get("role") for c in (ds.get("analysis") or {}).get("columns", [])}
    queries: list[str] = []
    specs: list[tuple[dict, str | None]] = []
    for col in ds["columns"]:
        role = roles.get(col["name"])
        if col["type"] not in ("text", "integer") or role not in LINKABLE_ROLES:
            continue
        if col["type"] == "integer" and role != "identifier" and not (
                role is None and re.search(r"(^|_)(id|no|code|number|ref)($|_)", col["name"])):
            continue
        table = sql.Identifier(ds["table_name"])
        name = sql.Identifier(col["name"])
        # Values are sampled for overlap; distinct count is computed over the whole source column.
        queries.append(sql.SQL("SELECT lower(trim({c})) AS v FROM {t} WHERE {c} IS NOT NULL AND trim({c}) <> '' GROUP BY 1 LIMIT {n}")
                       .format(c=name, t=table, n=sql.Literal(MAX_VALUES)).as_string())
        queries.append(sql.SQL("SELECT COUNT({c}) AS filled, COUNT(DISTINCT lower(trim({c}))) AS n_distinct FROM {t}")
                       .format(c=name, t=table).as_string())
        specs.append((col, role))
    results = await source.run_many(queries) if queries else []
    out = []
    for i, (col, role) in enumerate(specs):
        values_result, count_result = results[i * 2:i * 2 + 2]
        if isinstance(values_result, str) or isinstance(count_result, str):
            log.info("skipping inaccessible live link column %s.%s", ds["name"], col["label"])
            continue
        values = {str(r[0]) for r in values_result.rows if r and r[0] is not None}
        if not values:
            continue
        filled = int(count_result.rows[0][0] or 0) if count_result.rows else 0
        distinct = int(count_result.rows[0][1] or 0) if count_result.rows else 0
        out.append(ColumnValues(str(ds["id"]), ds["name"], ds["table_name"], col["name"], col["label"], role,
                                filled, values, {d for d in map(_digits, values) if len(d) >= 3}, distinct))
    return out


GENERIC_TOKENS = {"id", "no", "number", "num", "code", "ref", "key", "nr", "the", "of"}


def _singular(w: str) -> str:
    return w[:-3] + "y" if w.endswith("ies") else w[:-1] if w.endswith("s") and not w.endswith("ss") else w


def _tokens(v: ColumnValues) -> set[str]:
    """Meaningful words in a column's name. A bare "id" takes its dataset's name instead, so
    users.id and orders.user_id share "user"."""
    words = set(re.findall(r"[a-z]+", f"{v.label} {v.column}".lower())) - GENERIC_TOKENS
    if not words:
        # "Shop · /users" → "users": the connection's name is shared by all its routes, so it says nothing
        # and for API routes only the last segment counts: "/users/{id}/carts" holds carts
        name = re.sub(r"\{[^}]*\}", "", v.dataset_name.split("·")[-1]).strip().strip("/").split("/")[-1]
        words = set(re.findall(r"[a-z]+", name.lower())) - GENERIC_TOKENS
    return {_singular(w) for w in words}


def counting_numbers(values: set[str]) -> bool:
    """1, 2, 3 … N: row numbers and auto-increment IDs. Two such columns always "match"."""
    nums = [int(v) for v in values if v.isdigit()]
    if len(nums) < len(values) * 0.95 or not nums:
        return False
    lo, hi = min(nums), max(nums)
    return lo <= 10 and len(set(nums)) >= 0.8 * (hi - lo + 1)


def _counting(v: ColumnValues) -> bool:
    return counting_numbers({d for d in (_digits(t) for t in v.text) if d})


def compare(a: ColumnValues, b: ColumnValues) -> Candidate | None:
    if min(len(a.text), len(b.text)) <= 2:
        return None                      # yes/no and single-value columns relate everything to everything
    best: Candidate | None = None
    for normalise, (x, y) in (("text", (a.text, b.text)), ("digits", (a.digits, b.digits))):
        if not x or not y:
            continue
        if normalise == "digits" and (a.role not in ("identifier", None) or b.role not in ("identifier", None)):
            continue                     # digits-only matching is for codes and IDs, not categories
        if normalise == "text" and counting_numbers(x) and counting_numbers(y) and not (_tokens(a) & _tokens(b)):
            continue                     # "Order ID" 1..600 vs product "id" 1..194: coincidence
        if normalise == "digits" and (_counting(a) or _counting(b)):
            continue                     # "ADLZ001" → 1 meets every counting column
        common = len(x & y)
        pct = common / min(len(x), len(y))
        if common < MIN_MATCHED and not (common >= 2 and max(len(x), len(y)) <= SHARED_MAX_DISTINCT):
            continue
        if (a.unique or b.unique) and pct >= KEY_MATCH and common >= MIN_MATCHED:
            kind = "key"
        elif pct >= SHARED_MATCH and max(len(x), len(y)) <= SHARED_MAX_DISTINCT and a.role != "identifier" \
                and b.role != "identifier" and not counting_numbers(x):
            kind = "shared"
        else:
            continue
        c = Candidate(a, b, kind, normalise, round(pct, 3), common)
        if not best or (c.kind, c.match_pct) > (best.kind, best.match_pct):
            best = c
    return best


def rule_description(c: Candidate) -> str:
    l, r = c.left, c.right
    how = " (comparing the digits only)" if c.normalise == "digits" else ""
    if c.kind == "key":
        one, many = (l, r) if l.unique else (r, l)
        return (f"Each row in “{many.dataset_name}” can be matched to one row in “{one.dataset_name}” "
                f"by {many.label} = {one.label}{how}. {c.matched:,} values match.")
    return (f"“{l.dataset_name}” and “{r.dataset_name}” use the same {l.label} values "
            f"({c.matched:,} in common), so they can be compared side by side by {l.label}.")


class LinkReview(BaseModel):
    index: int
    plausible: bool = Field(description="False if the match is probably a coincidence, e.g. quantities matching IDs")
    description: str = Field(description="One plain sentence for a non-technical user saying how the two datasets relate")


class LinkReviews(BaseModel):
    links: list[LinkReview]


REVIEW_INSTRUCTIONS = """\
You check suggested links between a user's datasets. For each numbered suggestion you get the two
datasets, the two columns (with sample values and how many values match). Say whether the link is
plausible (same real-world thing on both sides: the same orders, customers, products, branches) or a
coincidence (e.g. counting numbers 1, 2, 3, years or quantities that happen to match), and write ONE
plain sentence (at most 25 words) describing the relationship for a non-technical user. Describe each
link on its own; never refer to other links. Keep the index numbers."""


async def review(settings: Settings, cands: list[Candidate]) -> None:
    """The AI describes each link and flags doubtful ones. Falls back to rules if it can't."""
    for c in cands:
        c.description = rule_description(c)
    if not cands:
        return
    from pydantic_ai import Agent

    lines = []
    for i, c in enumerate(cands):
        def side(v: ColumnValues) -> str:
            return f'"{v.dataset_name}".{v.label} (e.g. {", ".join(sorted(v.text)[:5])})'
        lines.append(f"{i}. {side(c.left)} ↔ {side(c.right)}; {c.matched} values match ({round(c.match_pct * 100)}%); "
                     f"kind={c.kind}; compared as {c.normalise}")
    try:
        agent = Agent(ask.make_model(settings), output_type=ask.output_spec(settings, LinkReviews),
                      instructions=REVIEW_INSTRUCTIONS, retries=1)
        out = (await agent.run("\n".join(lines))).output
    except Exception as e:  # noqa: BLE001 - rules already filled in
        log.info("link review unavailable: %s", e.__class__.__name__)
        return
    for r in out.links:
        if 0 <= r.index < len(cands) and r.description.strip():
            cands[r.index].plausible = r.plausible
            cands[r.index].description = r.description.strip()


async def detect(settings: Settings, app_conn, wh_conn, tenant: dict, svc=None) -> int:
    """Finds candidate links between every pair of the workspace's ready datasets and stores them.
    Decisions people already made (confirmed/rejected) are kept. Returns the number of suggestions."""
    cur = await app_conn.execute("SELECT * FROM datasets WHERE tenant_id = %s AND status = 'ready'",
                                 (tenant["id"],))
    datasets = await cur.fetchall()
    cols = {}
    for d in datasets:
        if d.get("source") != "live":
            cols[str(d["id"])] = await read_columns(wh_conn, tenant["slug"], d)
    if svc:
        from pamoq.sources import LiveSource
        live_groups: dict[str, list[dict]] = {}
        for d in datasets:
            if d.get("source") == "live":
                live_groups.setdefault(str(d["connection_id"]), []).append(d)
        for connection_id, group in live_groups.items():
            connection = await (await app_conn.execute(
                "SELECT * FROM connections WHERE id = %s AND tenant_id = %s", (connection_id, tenant["id"]))).fetchone()
            if not connection:
                continue
            source = LiveSource(svc, tenant, connection, group)
            for d in group:
                cols[str(d["id"])] = await read_live_columns(source, d)
    cands: list[Candidate] = []
    by_id = {str(d["id"]): d for d in datasets}
    for a, b in itertools.combinations(sorted(cols), 2):
        da, db = by_id[a], by_id[b]
        if (da.get("source") == "live" or db.get("source") == "live") and not (
                da.get("source") == db.get("source") == "live" and
                str(da.get("connection_id")) == str(db.get("connection_id"))):
            continue
        found = [c for x in cols[a] for y in cols[b] if (c := compare(x, y))]
        # Per pair of datasets keep the strongest link per column, so one ID column doesn't link to everything
        found.sort(key=lambda c: (c.kind == "key", c.match_pct, c.matched), reverse=True)
        used: set[str] = set()
        for c in found:
            ka, kb = f"a:{c.left.column}", f"b:{c.right.column}"
            if ka in used or kb in used:
                continue
            used |= {ka, kb}
            cands.append(c)
    await review(settings, cands)
    seen = []
    for c in cands:
        row = await (await app_conn.execute(
            """INSERT INTO dataset_links (id, tenant_id, left_dataset, left_column, right_dataset, right_column,
                 kind, normalise, match_pct, matched, description, plausible)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (left_dataset, left_column, right_dataset, right_column) DO UPDATE SET
                 kind = EXCLUDED.kind, normalise = EXCLUDED.normalise, match_pct = EXCLUDED.match_pct,
                 matched = EXCLUDED.matched, description = EXCLUDED.description, plausible = EXCLUDED.plausible
               RETURNING id""",
            (uuid.uuid4(), tenant["id"], c.left.dataset_id, c.left.column, c.right.dataset_id, c.right.column,
             c.kind, c.normalise, c.match_pct, c.matched, c.description, c.plausible))).fetchone()
        seen.append(row["id"])
    # Suggestions that no longer hold (data changed) disappear; decisions stay
    if not any(d.get("source") == "live" for d in datasets):
        await app_conn.execute(
            "DELETE FROM dataset_links WHERE tenant_id = %s AND status = 'suggested' AND NOT (id = ANY(%s))",
            (tenant["id"], seen))
    return len(cands)


def join_expr(alias: str, column: str, normalise: str) -> str:
    """The SQL expression a query must use to join on this link."""
    return NORMALISE_SQL[normalise].format(c=f'{alias}."{column}"')


def describe_for_ai(links: list[dict], datasets: dict[str, dict]) -> str:
    """Confirmed links, written for the query writer and reviewer."""
    if not links:
        return ("No confirmed links between these tables: do NOT join tables to each other. To compare them, "
                "aggregate each table on its own (e.g. by month or category) in separate CTEs and combine the "
                "aggregated results.")
    lines = ["Confirmed links between tables (the ONLY joins allowed between raw tables):"]
    for k in links:
        lt, rt = datasets[str(k["left_dataset"])]["table_name"], datasets[str(k["right_dataset"])]["table_name"]
        cond = f'{join_expr(lt, k["left_column"], k["normalise"])} = {join_expr(rt, k["right_column"], k["normalise"])}'
        use = "join rows on" if k["kind"] == "key" else "compare aggregates grouped by (never join raw rows on)"
        lines.append(f"- {k['description']} → {use}: {cond}")
    lines.append("Any other comparison: aggregate each table separately in CTEs, then combine the aggregates.")
    return "\n".join(lines)
