"""Side-by-side comparison of datasets that share no ID: each dataset is aggregated on its own
(per month, per shared category, or in total) and the aggregates are stacked into one result
(group, dataset, value). Nothing is joined row to row, so rows can't be double counted.
The SQL is written by pamoq, not the AI, and still goes through the SQL gates."""

import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

MAX_GROUPS = 12
MONEY = re.compile(r"sales|revenue|amount|price|income|value|paid|spend|cost|kes|usd|ngn|zar|ghs|ugx|tzs", re.IGNORECASE)


CURRENCY = re.compile(r"\b(kes|ksh|usd|ngn|zar|ghs|ugx|tzs|rwf|eur|gbp)\b|_(kes|usd|ngn|zar|ghs|ugx|tzs)\b", re.IGNORECASE)


def _currency(text: str) -> str:
    """The currency a column names, if any ("Sales (KES)", "revenue_usd"); "" if it doesn't say."""
    m = CURRENCY.search(text)
    return (m.group(1) or m.group(2)).lower().replace("ksh", "kes") if m else ""


class CompareItem(BaseModel):
    dataset_id: str
    measure: str | None = None                 # column name; None = number of rows
    agg: Literal["sum", "avg", "count"] = "sum"
    date_column: str | None = None             # for by="month"
    category_column: str | None = None         # for by="category"


class CompareIn(BaseModel):
    by: Literal["month", "category", "total"]
    items: list[CompareItem] = Field(min_length=2, max_length=6)


class CompareError(ValueError):
    """Shown to the user."""


@dataclass
class Built:
    sql: str
    chart: str
    title: str
    question: str
    relative: bool = False     # different measures: each dataset shown as % of its own total
    facts: dict = field(default_factory=dict)   # what it computes, for titles.py


def _q(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


def _lit(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def build(body: CompareIn, datasets: dict[str, dict], schema: str) -> Built:
    names: list[str] = []
    parts: list[str] = []
    measures: list[str] = []
    kinds: list[str] = []      # what each measure is, so money compares with money
    for it in body.items:
        ds = datasets.get(it.dataset_id)
        if not ds:
            raise CompareError("One of those datasets isn't in your workspace.")
        cols = {c["name"]: c for c in ds["columns"]}
        name = ds["name"]
        while name in names:
            name += " (2)"
        names.append(name)
        if it.agg == "count" or not it.measure:
            value, mlabel = "COUNT(*)", "Rows"
        else:
            m = cols.get(it.measure)
            if not m or m["type"] not in ("integer", "decimal"):
                raise CompareError(f"Choose a number column to compare in “{ds['name']}”.")
            fn = "AVG" if it.agg == "avg" else "SUM"
            value, mlabel = f"ROUND({fn}({_q(m['name'])})::numeric, 2)", ("Average " if fn == "AVG" else "Total ") + m["label"]
        measures.append(mlabel)
        kinds.append(("avg:" if it.agg == "avg" else "") + (
            "money:" + _currency(f"{it.measure} {cols[it.measure]['label']}")
            if it.measure and MONEY.search(f"{it.measure} {cols[it.measure]['label']}") else
            "rows" if not it.measure or it.agg == "count" else cols[it.measure]["label"].lower()))
        t = f"{_q(schema)}.{_q(ds['table_name'])}"
        if body.by == "month":
            d = cols.get(it.date_column or "")
            if not d or d["type"] not in ("date", "timestamp"):
                raise CompareError(f"Choose a date column in “{ds['name']}” to compare by month.")
            parts.append(f"SELECT date_trunc('month', {_q(d['name'])})::date AS month, {_lit(name)} AS dataset, "
                         f"{value} AS value FROM {t} WHERE {_q(d['name'])} IS NOT NULL GROUP BY 1")
        elif body.by == "category":
            c = cols.get(it.category_column or "")
            if not c:
                raise CompareError(f"Choose the column to group “{ds['name']}” by.")
            key = f"initcap(lower(btrim({_q(c['name'])}::text)))"
            parts.append(f"SELECT COALESCE(NULLIF({key}, ''), '(empty)') AS grp, {_lit(name)} AS dataset, "
                         f"{value} AS value FROM {t} GROUP BY 1")
        else:
            parts.append(f"SELECT {_lit(name)} AS dataset, {value} AS value FROM {t}")

    union = " UNION ALL ".join(f"({p})" for p in parts)
    # A column that doesn't name its currency ("amount") matches one that does ("Sales (KES)");
    # only two different named currencies conflict
    named = {k.split("money:")[1] for k in kinds if "money:" in k} - {""}
    if len(named) <= 1:
        kinds = [re.sub(r"money:\w*", "money", k) for k in kinds]
    same_measure = len(set(kinds)) == 1
    what = measures[0] if len(set(measures)) == 1 else " vs ".join(dict.fromkeys(measures))
    listed = ", ".join(names[:-1]) + " and " + names[-1]
    # Different measures (amount vs units) can't share one scale: show each as a share of its own total
    rel = not same_measure and body.by != "total"
    value_col = ("ROUND((value * 100.0 / NULLIF(SUM(value) OVER (PARTITION BY dataset), 0))::numeric, 1) AS share_pct"
                 if rel else "value")
    agg = "count" if all(not i.measure or i.agg == "count" for i in body.items) else (
        "avg" if all(i.agg == "avg" for i in body.items if i.measure) else "sum")

    def facts(chart: str, dimension: str | None = None, grain: str | None = None) -> dict:
        note = f"compares the datasets {listed}, one line/bar per dataset"
        if rel:
            note += "; each dataset shown as its share (%) of its own total, because they measure different things"
        return {"chart": chart, "agg": agg, "measure": None if agg == "count" else what,
                "dimension": dimension, "grain": grain, "note": note}

    if body.by == "month":
        sql = f"SELECT month, dataset, {value_col} FROM ({union}) AS s ORDER BY month, dataset"
        title = "Share of each dataset's total by month (%)" if rel else f"{what} by month"
        return Built(sql, "line", title, f"Compare {what.lower()} by month: {listed}", rel,
                     facts("line", "date", "month"))
    if body.by == "category":
        label = next((datasets[i.dataset_id]["columns"] for i in body.items), [])
        group = next((c["label"] for c in label if c["name"] == body.items[0].category_column), "group")
        alias = _q(group.lower()[:40] or "group")
        sql = (f"WITH s AS ({union}), top AS (SELECT grp FROM s GROUP BY grp ORDER BY SUM(value) DESC NULLS LAST "
               f"LIMIT {MAX_GROUPS}) SELECT grp AS {alias}, dataset, {value_col} FROM s "
               f"WHERE grp IN (SELECT grp FROM top) ORDER BY grp, dataset")
        title = f"Share of each dataset's total by {group} (%)" if rel else f"{what} by {group}"
        f = facts("bar", group)
        f["top"] = MAX_GROUPS
        return Built(sql, "bar", title, f"Compare {what.lower()} by {group.lower()}: {listed}", rel, f)
    if not same_measure:   # totals in different units: a table, never one bar scale
        parts_m = " UNION ALL ".join(f"(SELECT {_lit(n)} AS dataset, {_lit(m)} AS measure, value FROM ({p}) AS x)"
                                     for n, m, p in zip(names, measures, parts, strict=True))
        return Built(f"SELECT dataset, measure, value FROM ({parts_m}) AS s", "table", "Totals",
                     f"Compare totals: {listed}", facts=facts("table"))
    sql = f"SELECT dataset, value FROM ({union}) AS s ORDER BY value DESC NULLS LAST"
    return Built(sql, "bar", what, f"Compare {what.lower()}: {listed}", facts=facts("bar", "dataset"))
