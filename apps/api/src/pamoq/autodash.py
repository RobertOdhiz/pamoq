"""pamoq's own starter dashboard: picks sensible charts from the column profile.

Deterministic rules instead of Metabase's x-ray name-guessing, so every upload gets a useful
dashboard. Charts are Metabase native-SQL cards, which the AI agent can also create later.
"""

import re
from dataclasses import dataclass, field

import polars as pl

from pamoq.ingest import Column

MONEY_RE = re.compile(r"revenue|sales|amount|total|price|income|value|cost|spend|profit|paid|fee")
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
        looks_like_id = ID_RE.search(self.name) or (self.type == "integer" and self.distinct == self.rows)
        return not looks_like_id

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


@dataclass
class CardSpec:
    name: str
    display: str            # scalar | line | bar | row | pie
    sql: str
    size: tuple[int, int]   # width, height on Metabase's 24-column grid
    settings: dict = field(default_factory=dict)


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
    primary = next((m for m in measures if MONEY_RE.search(m.name)), measures[0] if measures else None)
    dates = [p for p in profiles if p.is_date]
    categories = sorted((p for p in profiles if p.is_category), key=lambda p: p.distinct)

    if primary:
        value_sql, value_label = f"SUM({_q(primary.name)})", f"Total {_humanize(primary.label)}"
    else:
        value_sql, value_label = "COUNT(*)", "Rows"

    cards = [CardSpec("Rows", "scalar", f"SELECT COUNT(*) AS rows FROM {t}", (6, 3))]
    for m in ([primary] if primary else []) + [m for m in measures if m is not primary][:2]:
        cards.append(CardSpec(f"Total {_humanize(m.label)}", "scalar",
                              f"SELECT SUM({_q(m.name)}) AS total FROM {t}", (6, 3)))
    if primary and len(cards) < 4:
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
