"""pamoq's own starter dashboard: picks sensible charts from the column profile.

Deterministic rules instead of guessing from column names, so every upload gets a useful
dashboard. Charts are SQL cards that pamoq draws itself; the AI agent can add more later.
"""

import re
from dataclasses import dataclass, field

import polars as pl
from psycopg import sql
from psycopg.rows import tuple_row

from pamoq.ingest import Column

MONEY_RE = re.compile(r"revenue|sales|amount|total|price|income|value|cost|spend|profit|paid|fee")
# Measures where a sum is meaningless: show averages instead
AVG_RE = re.compile(r"rating|score|percent|pct|rate$|_rate|ratio|discount|age$|^age|average|avg|mean")
ID_RE = re.compile(r"(^|_)(id|uuid|key|code|number|no)$")
MAX_CATEGORY_VALUES = 25
MAX_BREAKDOWNS = 4


@dataclass
class Profile:
    """Facts about a column computed at load time."""
    name: str
    label: str
    type: str
    distinct: int
    rows: int
    min: str | None = None
    max: str | None = None

    @property
    def is_measure(self) -> bool:
        if self.type not in ("integer", "decimal"):
            return False
        # Unique integers are usually IDs, but not money/scores, and not in tiny tables
        unique_int = (self.type == "integer" and self.distinct == self.rows and self.rows >= 50
                      and not MONEY_RE.search(self.name) and not AVG_RE.search(self.name))
        looks_like_id = ID_RE.search(self.name) or unique_int
        return not looks_like_id

    @property
    def agg(self) -> str:
        return "AVG" if AVG_RE.search(self.name) else "SUM"

    @property
    def agg_label(self) -> str:
        return "Average" if self.agg == "AVG" else "Total"

    @property
    def is_category(self) -> bool:
        # Needs repeated values: a column where every value is unique (names, emails) isn't a grouping
        return (self.type in ("text", "boolean") and 1 < self.distinct <= MAX_CATEGORY_VALUES
                and self.distinct < self.rows)

    @property
    def is_date(self) -> bool:
        return self.type in ("date", "timestamp") and self.distinct > 1


def profile(df: pl.DataFrame, columns: list[Column]) -> list[Profile]:
    out = []
    for c in columns:
        s = df[c.name]
        p = Profile(name=c.name, label=c.label, type=c.type, distinct=s.n_unique(), rows=df.height)
        if p.type in ("date", "timestamp") and s.null_count() < len(s):
            p.min, p.max = str(s.min()), str(s.max())
        out.append(p)
    return out


async def profile_sql(conn, schema: str, table: str, columns: list[Column]) -> list[Profile]:
    """Same facts as profile(), computed in Postgres for tables loaded by connectors."""
    parts = [sql.SQL("COUNT(*)")]
    for c in columns:
        ident = sql.Identifier(c.name)
        parts.append(sql.SQL("COUNT(DISTINCT {})").format(ident))
        if c.type in ("date", "timestamp"):
            parts += [sql.SQL("MIN({})::text").format(ident), sql.SQL("MAX({})::text").format(ident)]
    # Tuple rows regardless of the connection's row factory (pools here default to dicts)
    cur = conn.cursor(row_factory=tuple_row)
    await cur.execute(sql.SQL("SELECT {} FROM {}").format(
        sql.SQL(", ").join(parts), sql.Identifier(schema, table)))
    row = list(await cur.fetchone())
    rows, i, out = row[0], 1, []
    for c in columns:
        p = Profile(name=c.name, label=c.label, type=c.type, distinct=row[i], rows=rows)
        i += 1
        if c.type in ("date", "timestamp"):
            p.min, p.max = row[i], row[i + 1]
            i += 2
        out.append(p)
    return out


@dataclass
class CardSpec:
    name: str
    display: str            # scalar | line | bar | row | pie
    sql: str
    size: tuple[int, int]   # width, height on a 24-column grid
    settings: dict = field(default_factory=dict)
    # What the chart computes, in words (measure, agg, dimension, grain): the facts titles are written from
    facts: dict = field(default_factory=dict)
    subtitle: str = ""


def _q(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


def _humanize(label: str) -> str:
    return label.strip()


def _time_grain(p: Profile) -> str:
    if not (p.min and p.max):
        return "month"
    days = (pl.Series([p.max]).str.to_datetime(strict=False)[0]
            - pl.Series([p.min]).str.to_datetime(strict=False)[0]).days
    if days <= 62:
        return "day"
    if days <= 366:
        return "week"
    return "month"


def plan_cards(schema: str, table: str, profiles: list[Profile]) -> list[CardSpec]:
    t = f"{_q(schema)}.{_q(table)}"
    measures = [p for p in profiles if p.is_measure]
    summable = [m for m in measures if m.agg == "SUM"]
    primary = next((m for m in measures if MONEY_RE.search(m.name) and m.agg == "SUM"),
                   (summable or measures or [None])[0])
    dates = [p for p in profiles if p.is_date]
    categories = sorted((p for p in profiles if p.is_category), key=lambda p: p.distinct)

    if primary:
        value_sql = f"{primary.agg}({_q(primary.name)})"
        value_label = f"{primary.agg_label} {_humanize(primary.label)}"
    else:
        value_sql, value_label = "COUNT(*)", "Rows"

    cards = [CardSpec("Rows", "scalar", f"SELECT COUNT(*) AS rows FROM {t}", (6, 3))]
    for m in ([primary] if primary else []) + [m for m in measures if m is not primary][:2]:
        cards.append(CardSpec(f"{m.agg_label} {_humanize(m.label)}", "scalar",
                              f"SELECT ROUND({m.agg}({_q(m.name)})::numeric, 2) AS value FROM {t}",
                              (6, 3)))
    if primary and primary.agg == "SUM" and len(cards) < 4:
        cards.append(CardSpec(f"Average {_humanize(primary.label)}", "scalar",
                              f"SELECT AVG({_q(primary.name)}) AS average FROM {t}", (6, 3)))

    if dates:
        d = dates[0]
        grain = _time_grain(d)
        cards.append(CardSpec(
            f"{value_label} by {grain}", "line",
            f"SELECT date_trunc('{grain}', {_q(d.name)})::date AS {grain}, {value_sql} AS value "
            f"FROM {t} WHERE {_q(d.name)} IS NOT NULL GROUP BY 1 ORDER BY 1",
            (24, 6),
            {"graph.dimensions": [grain], "graph.metrics": ["value"],
             "graph.x_axis.title_text": _humanize(d.label), "graph.y_axis.title_text": value_label},
        ))

    for i, c in enumerate(categories[:MAX_BREAKDOWNS]):
        few = c.distinct <= 5 and i == 0
        cards.append(CardSpec(
            f"{value_label} by {_humanize(c.label)}", "pie" if few else "row",
            f"SELECT COALESCE({_q(c.name)}::text, '(empty)') AS category, {value_sql} AS value "
            f"FROM {t} GROUP BY 1 ORDER BY 2 DESC LIMIT {MAX_CATEGORY_VALUES}",
            (12, 6),
            {"graph.dimensions": ["category"], "graph.metrics": ["value"],
             "pie.dimension": "category", "pie.metric": "value"},
        ))
    return cards


def layout(cards: list[CardSpec]) -> list[dict]:
    """Flow cards left to right on a 24-column grid."""
    placed, row, col, row_h = [], 0, 0, 0
    for i, c in enumerate(cards):
        w, h = c.size
        if col + w > 24:
            row, col, row_h = row + row_h, 0, 0
        placed.append({"index": i, "row": row, "col": col, "size_x": w, "size_y": h})
        col, row_h = col + w, max(row_h, h)
    return placed
