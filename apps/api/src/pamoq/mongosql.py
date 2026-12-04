"""Runs pamoq's SQL on MongoDB, by translating it into a read-only aggregation pipeline.

Everything in pamoq (the question agents, the dashboards, the SQL editor) writes one checked
PostgreSQL SELECT. For a MongoDB collection that query is translated here, so the same checks apply
and nothing in pamoq has to learn a second query language.

The translation covers what analysis needs from one collection: filters, grouping, COUNT / SUM /
AVG / MIN / MAX (and COUNT DISTINCT), date_trunc, CASE, COALESCE, arithmetic, ORDER BY, LIMIT and
OFFSET. JOINs, subqueries, CTEs, UNION and window functions are refused with a message the model
can act on. The pipeline is made only of read stages ($match, $group, $project, $addFields, $sort,
$skip, $limit), and `validate()` refuses anything else, so it can never write ($out, $merge) or run
code ($function, $where, $accumulator) on the server.
"""

import datetime as dt
import re
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError


class Unsupported(ValueError):
    """Written to be fed back to the model, so it can rewrite the query in a form that translates."""


READ_STAGES = {"$match", "$group", "$project", "$addFields", "$sort", "$skip", "$limit", "$count", "$sample"}
FORBIDDEN_OPERATORS = {"$out", "$merge", "$function", "$accumulator", "$where", "$lookup", "$unionWith",
                       "$graphLookup", "$currentOp", "$listSessions", "$planCacheStats", "$documents"}
SHAPE_HELP = ("This data is in MongoDB: query one collection with one SELECT (WHERE, GROUP BY, "
              "COUNT/SUM/AVG/MIN/MAX, ORDER BY, LIMIT). No JOINs, subqueries, WITH or window functions.")
UNITS = {"second", "minute", "hour", "day", "week", "month", "quarter", "year"}


@dataclass
class Column:
    name: str            # the column name pamoq uses in SQL
    path: str            # dotted path in the documents, e.g. "customer.city"
    type: str = "text"   # text | integer | decimal | date | timestamp | boolean


@dataclass
class Pipeline:
    collection: str
    stages: list[dict]
    columns: list[str]                       # output column names, in SELECT order
    fields: list[str] = field(default_factory=list)   # the matching field names in the documents


def validate(stages: list[dict]) -> None:
    """Refuses any stage or operator that could write, run code or read another collection."""
    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in FORBIDDEN_OPERATORS:
                    raise Unsupported(f"{k} is not allowed: pamoq only reads.")
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    for stage in stages:
        if not isinstance(stage, dict) or len(stage) != 1:
            raise Unsupported("Each pipeline stage must have exactly one operator.")
        name = next(iter(stage))
        if name not in READ_STAGES:
            raise Unsupported(f"The stage {name} is not allowed: pamoq only reads.")
        walk(stage[name])


def translate(sql: str, collections: dict[str, dict[str, Column]], max_rows: int = 5000) -> Pipeline:
    """sql: one checked SELECT (pamoq's wrapper `SELECT * FROM (...) AS answer LIMIT n` is understood).
    collections: {table name pamoq uses: {column name: Column}}."""
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except ParseError as e:
        raise Unsupported(f"The query is not valid SQL: {str(e).splitlines()[0]}") from None
    limit = max_rows
    tree, outer_limit = _unwrap(tree)
    if outer_limit is not None:
        limit = min(limit, outer_limit)
    if not isinstance(tree, exp.Select):
        raise Unsupported(SHAPE_HELP)
    if tree.args.get("with") or tree.args.get("joins") or tree.find(exp.Window) or tree.find(exp.Union):
        raise Unsupported(SHAPE_HELP)
    source = tree.args.get("from") or tree.args.get("from_")
    table = source.this if source else None
    if not isinstance(table, exp.Table):
        raise Unsupported(SHAPE_HELP)
    if table.name not in collections:
        raise Unsupported(f"There is no collection called {table.name}.")
    for sub in tree.find_all(exp.Subquery, exp.Exists):
        raise Unsupported(SHAPE_HELP)
    if any(isinstance(n, exp.Select) and n is not tree for n in tree.walk()):
        raise Unsupported(SHAPE_HELP)
    return _Builder(collections[table.name], table.name, table.alias_or_name).build(tree, limit)


def _unwrap(tree: exp.Expression) -> tuple[exp.Expression, int | None]:
    """`SELECT * FROM (inner) AS answer LIMIT n` → (inner, n)."""
    if (isinstance(tree, exp.Select) and len(tree.expressions) == 1 and isinstance(tree.expressions[0], exp.Star)
            and not tree.args.get("where") and not tree.args.get("group")):
        source = tree.args.get("from") or tree.args.get("from_")
        if source and isinstance(source.this, exp.Subquery):
            lim = tree.args.get("limit")
            n = int(lim.expression.name) if lim is not None and lim.expression.is_int else None
            return source.this.this, n
    return tree, None


def _int(node: exp.Expression | None) -> int | None:
    if node is None:
        return None
    value = node.expression if isinstance(node, (exp.Limit, exp.Offset)) else node
    if isinstance(value, exp.Literal) and value.is_int:
        return int(value.name)
    raise Unsupported("LIMIT and OFFSET take a whole number.")


AGGS = (exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max)
DATE_TYPES = {"date", "timestamp"}


class _Builder:
    def __init__(self, columns: dict[str, Column], collection: str, alias: str):
        self.columns = {k.lower(): v for k, v in columns.items()}
        self.collection = collection
        self.alias = alias.lower()
        self.accumulators: dict[str, dict] = {}   # field → accumulator
        self.distinct: set[str] = set()           # accumulators that are COUNT DISTINCT sets
        self.keys: list[tuple[exp.Expression, str]] = []   # group keys (expression, field)
        self.grouped = False

    # --- expressions --------------------------------------------------------------------------
    def column(self, node: exp.Column) -> Column:
        if node.table and node.table.lower() not in (self.alias, self.collection.lower()):
            raise Unsupported(SHAPE_HELP)
        c = self.columns.get(node.name.lower())
        if not c:
            raise Unsupported(f"There is no column called {node.name}. Columns: {', '.join(v.name for v in self.columns.values())}.")
        return c

    def is_date(self, node: exp.Expression) -> bool:
        if isinstance(node, exp.Column):
            return self.column(node).type in DATE_TYPES
        if isinstance(node, (exp.DateTrunc, exp.TimestampTrunc, exp.CurrentDate, exp.CurrentTimestamp)):
            return True
        if isinstance(node, exp.Cast):
            return node.to.this in (exp.DataType.Type.DATE, exp.DataType.Type.TIMESTAMP, exp.DataType.Type.TIMESTAMPTZ)
        return False

    def expr(self, node: exp.Expression):
        if self.grouped:
            for key, f in self.keys:
                if node == key:
                    return f"$_id.{f}"
            if isinstance(node, AGGS):
                return self.aggregate(node)
        elif isinstance(node, AGGS):
            raise Unsupported("Aggregates (COUNT, SUM…) can't be used in WHERE; use HAVING.")
        if isinstance(node, exp.Paren):
            return self.expr(node.this)
        if isinstance(node, exp.Alias):
            return self.expr(node.this)
        if isinstance(node, exp.Column):
            if self.grouped:
                raise Unsupported(f"{node.name} must be in GROUP BY or inside an aggregate like SUM().")
            return "$" + self.column(node).path
        if isinstance(node, exp.Literal):
            if node.is_string:
                return {"$literal": node.name}
            return float(node.name) if any(ch in node.name for ch in ".eE") else int(node.name)
        if isinstance(node, exp.Null):
            return None
        if isinstance(node, exp.Boolean):
            return node.this
        if isinstance(node, exp.Neg):
            return {"$multiply": [-1, self.expr(node.this)]}
        if isinstance(node, (exp.Add, exp.Sub)) and isinstance(node.expression, exp.Interval):
            unit, amount = self.interval(node.expression)
            op = "$dateAdd" if isinstance(node, exp.Add) else "$dateSubtract"
            return {op: {"startDate": self.expr(node.this), "unit": unit, "amount": amount}}
        binary = {exp.Add: "$add", exp.Sub: "$subtract", exp.Mul: "$multiply", exp.Div: "$divide", exp.Mod: "$mod"}
        for cls, op in binary.items():
            if isinstance(node, cls):
                return {op: [self.expr(node.this), self.expr(node.expression)]}
        compare = {exp.EQ: "$eq", exp.NEQ: "$ne", exp.GT: "$gt", exp.GTE: "$gte", exp.LT: "$lt", exp.LTE: "$lte"}
        for cls, op in compare.items():
            if isinstance(node, cls):
                left, right = self.comparable(node.this, node.expression)
                return {op: [left, right]}
        if isinstance(node, exp.And):
            return {"$and": [self.expr(node.this), self.expr(node.expression)]}
        if isinstance(node, exp.Or):
            return {"$or": [self.expr(node.this), self.expr(node.expression)]}
        if isinstance(node, exp.Not):
            inner = node.this
            if isinstance(inner, exp.Is):                 # x IS NOT NULL
                return {"$ne": [{"$ifNull": [self.expr(inner.this), None]}, None]}
            return {"$not": [self.expr(inner)]}
        if isinstance(node, exp.Is):
            if not isinstance(node.expression, exp.Null):
                raise Unsupported("Only IS NULL and IS NOT NULL are supported.")
            return {"$ne" if node.args.get("negate") else "$eq": [{"$ifNull": [self.expr(node.this), None]}, None]}
        if isinstance(node, exp.In):
            if node.args.get("query"):
                raise Unsupported(SHAPE_HELP)
            values = [self.comparable(node.this, v)[1] for v in node.expressions]
            return {"$in": [self.expr(node.this), values]}
        if isinstance(node, exp.Between):
            low = self.comparable(node.this, node.args["low"])[1]
            high = self.comparable(node.this, node.args["high"])[1]
            x = self.expr(node.this)
            return {"$and": [{"$gte": [x, low]}, {"$lte": [x, high]}]}
        if isinstance(node, (exp.Like, exp.ILike)):
            pattern = node.expression
            if not (isinstance(pattern, exp.Literal) and pattern.is_string):
                raise Unsupported("LIKE needs a text pattern, e.g. LIKE '%nairobi%'.")
            return {"$regexMatch": {"input": {"$toString": {"$ifNull": [self.expr(node.this), ""]}},
                                    "regex": _like_to_regex(pattern.name),
                                    **({"options": "i"} if isinstance(node, exp.ILike) else {})}}
        if isinstance(node, exp.Coalesce):
            args = [node.this, *node.expressions]
            out = self.expr(args[-1])
            for a in reversed(args[:-1]):
                out = {"$ifNull": [self.expr(a), out]}
            return out
        if isinstance(node, exp.Nullif):
            x = self.expr(node.this)
            return {"$cond": [{"$eq": [x, self.expr(node.expression)]}, None, x]}
        if isinstance(node, exp.Case):
            branches = [{"case": self.expr(w.this), "then": self.expr(w.args["true"])} for w in node.args["ifs"]]
            default = node.args.get("default")
            return {"$switch": {"branches": branches, "default": self.expr(default) if default else None}}
        if isinstance(node, exp.If):
            return {"$cond": [self.expr(node.this), self.expr(node.args["true"]),
                              self.expr(node.args["false"]) if node.args.get("false") else None]}
        if isinstance(node, exp.Lower):
            return {"$toLower": self.expr(node.this)}
        if isinstance(node, exp.Upper):
            return {"$toUpper": self.expr(node.this)}
        if isinstance(node, exp.Length):
            return {"$strLenCP": {"$toString": {"$ifNull": [self.expr(node.this), ""]}}}
        if isinstance(node, exp.Trim):
            return {"$trim": {"input": self.expr(node.this)}}
        if isinstance(node, (exp.Concat, exp.DPipe)):
            parts = node.expressions if isinstance(node, exp.Concat) else [node.this, node.expression]
            return {"$concat": [{"$toString": {"$ifNull": [self.expr(p), ""]}} for p in parts]}
        if isinstance(node, exp.Round):
            places = node.args.get("decimals")
            return {"$round": [self.expr(node.this), self.expr(places) if places is not None else 0]}
        if isinstance(node, exp.Abs):
            return {"$abs": self.expr(node.this)}
        if isinstance(node, exp.Ceil):
            return {"$ceil": self.expr(node.this)}
        if isinstance(node, exp.Floor):
            return {"$floor": self.expr(node.this)}
        if isinstance(node, (exp.DateTrunc, exp.TimestampTrunc)):
            unit = (node.args.get("unit").name if node.args.get("unit") is not None else "").lower()
            if unit not in UNITS:
                raise Unsupported(f"date_trunc unit '{unit}' isn't supported; use day, week, month, quarter or year.")
            return {"$dateTrunc": {"date": self.as_date(node.this), "unit": unit,
                                   **({"startOfWeek": "monday"} if unit == "week" else {})}}
        if isinstance(node, exp.Extract):
            part = node.this.name.lower()
            d = self.as_date(node.expression)
            ops = {"year": "$year", "month": "$month", "day": "$dayOfMonth", "hour": "$hour", "minute": "$minute",
                   "week": "$isoWeek", "doy": "$dayOfYear", "quarter": None, "dow": None, "isodow": "$isoDayOfWeek"}
            if part == "quarter":
                return {"$ceil": {"$divide": [{"$month": d}, 3]}}
            if part == "dow":
                return {"$subtract": [{"$dayOfWeek": d}, 1]}
            if part not in ops:
                raise Unsupported(f"EXTRACT({part}) isn't supported.")
            return {ops[part]: d}
        if isinstance(node, exp.TimeToStr):       # to_char(d, 'YYYY-MM'): sqlglot gives strftime codes
            fmt = node.args.get("format")
            if not (isinstance(fmt, exp.Literal) and fmt.is_string) or re.search(r"%[^YmdHMSjV%]", fmt.name):
                raise Unsupported("to_char supports formats made of YYYY, MM, DD, HH24, MI and SS.")
            return {"$dateToString": {"date": self.as_date(node.this), "format": fmt.name}}
        if isinstance(node, exp.CurrentDate):
            return {"$dateTrunc": {"date": "$$NOW", "unit": "day"}}
        if isinstance(node, exp.CurrentTimestamp):
            return "$$NOW"
        if isinstance(node, exp.Anonymous) and node.name.lower() == "now":
            return "$$NOW"
        if isinstance(node, exp.Cast):
            return self.cast(node)
        if isinstance(node, exp.Distinct):
            raise Unsupported("Use COUNT(DISTINCT column) or SELECT DISTINCT.")
        raise Unsupported(f"{node.sql(dialect='postgres')[:60]} can't be run on MongoDB. {SHAPE_HELP}")

    def comparable(self, left: exp.Expression, right: exp.Expression):
        """A date column compared with '2025-01-31' compares dates, not text."""
        lx, rx = self.expr(left), self.expr(right)
        if self.is_date(left) and isinstance(right, exp.Literal) and right.is_string:
            rx = _date_literal(right.name)
        elif self.is_date(right) and isinstance(left, exp.Literal) and left.is_string:
            lx = _date_literal(left.name)
        return lx, rx

    def as_date(self, node: exp.Expression):
        x = self.expr(node)
        return x if self.is_date(node) else {"$toDate": x}

    def cast(self, node: exp.Cast):
        x = self.expr(node.this)
        t = node.to.this
        T = exp.DataType.Type
        if isinstance(node.this, exp.Literal) and node.this.is_string and t in (T.DATE, T.TIMESTAMP, T.TIMESTAMPTZ):
            return _date_literal(node.this.name)
        if t in (T.TEXT, T.VARCHAR, T.CHAR, T.NVARCHAR, T.NCHAR):
            return {"$toString": x}
        if t in (T.INT, T.BIGINT, T.SMALLINT, T.TINYINT):
            return {"$toLong": x}
        if t in (T.DECIMAL, T.DOUBLE, T.FLOAT, T.BIGDECIMAL):
            return {"$toDouble": x}
        if t == T.DATE:
            return {"$dateTrunc": {"date": self.as_date(node.this), "unit": "day"}}
        if t in (T.TIMESTAMP, T.TIMESTAMPTZ):
            return self.as_date(node.this)
        if t == T.BOOLEAN:
            return {"$toBool": x}
        raise Unsupported(f"Casting to {node.to.sql()} isn't supported on MongoDB.")

    def interval(self, node: exp.Interval) -> tuple[str, int]:
        value = node.this.name if node.this is not None else ""
        unit = node.args.get("unit").name.lower() if node.args.get("unit") is not None else ""
        m = re.fullmatch(r"\s*(\d+)\s*([a-z]*)\s*", value.lower())
        if not m:
            raise Unsupported("Use intervals like INTERVAL '30 days'.")
        unit = (unit or m.group(2)).rstrip("s")
        if unit not in UNITS:
            raise Unsupported("Use intervals in days, weeks, months or years.")
        return unit, int(m.group(1))

    def aggregate(self, node: exp.Expression) -> str:
        """An aggregate becomes a $group accumulator; returns the expression that reads it."""
        name = f"a{len(self.accumulators)}"
        inner = node.this
        if isinstance(node, exp.Count):
            if isinstance(inner, exp.Star) or inner is None:
                acc = {"$sum": 1}
            elif isinstance(inner, exp.Distinct):
                target = inner.expressions[0]
                with _ungrouped(self):
                    self.accumulators[name] = {"$addToSet": self.expr(target)}
                self.distinct.add(name)
                return {"$size": {"$filter": {"input": f"${name}", "cond": {"$ne": ["$$this", None]}}}}
            else:
                with _ungrouped(self):
                    x = self.expr(inner)
                acc = {"$sum": {"$cond": [{"$eq": [{"$ifNull": [x, None]}, None]}, 0, 1]}}
        else:
            if isinstance(inner, exp.Distinct):
                raise Unsupported("Only COUNT(DISTINCT …) is supported.")
            op = {exp.Sum: "$sum", exp.Avg: "$avg", exp.Min: "$min", exp.Max: "$max"}[type(node)]
            with _ungrouped(self):
                acc = {op: self.expr(inner)}
        self.accumulators[name] = acc
        return f"${name}"

    # --- the query ----------------------------------------------------------------------------
    def build(self, tree: exp.Select, limit: int) -> Pipeline:
        selects = list(tree.expressions)
        if any(isinstance(s, exp.Star) for s in selects):
            if len(selects) != 1 or tree.args.get("group"):
                raise Unsupported("SELECT * can't be combined with other columns or GROUP BY.")
            selects = [exp.column(c.name) for c in self.columns.values()]
        names = [_output_name(s, i) for i, s in enumerate(selects)]
        bare = [s.this if isinstance(s, exp.Alias) else s for s in selects]
        stages: list[dict] = []

        where = tree.args.get("where")
        if where is not None:
            stages.append({"$match": {"$expr": self.expr(where.this)}})

        group = tree.args.get("group")
        has_agg = any(n.find(*AGGS) for n in bare) or (tree.args.get("having") is not None)
        distinct = tree.args.get("distinct") is not None
        if group is not None or has_agg or distinct:
            group_by = list(group.expressions) if group is not None else (bare if distinct else [])
            for i, g in enumerate(group_by):
                g = self.resolve(g, bare, names)
                self.keys.append((g, f"k{i}"))
            key_doc = {f: self.expr(g) for g, f in self.keys} if self.keys else None
            self.grouped = True
            outputs = {f"c{i}": self.expr(b) for i, b in enumerate(bare)}
            having = tree.args.get("having")
            having_expr = self.expr(having.this) if having is not None else None
            stages.append({"$group": {"_id": key_doc, **self.accumulators}})
            if having_expr is not None:
                stages.append({"$match": {"$expr": having_expr}})
        else:
            outputs = {f"c{i}": self.expr(b) for i, b in enumerate(bare)}

        # Sort keys are computed alongside the outputs, then dropped
        sort, helpers = {}, {}
        order = tree.args.get("order")
        for j, o in enumerate(order.expressions if order is not None else []):
            target = self.resolve(o.this, bare, names)
            if target in bare:
                key = f"c{bare.index(target)}"
                value = f"${key}"
            else:
                key = f"s{j}"
                helpers[key] = self.expr(target)
                value = f"${key}"
            desc = bool(o.args.get("desc"))
            if not desc:   # Postgres puts empty values last in ascending order; MongoDB puts them first
                helpers[f"n{j}"] = {"$cond": [{"$eq": [{"$ifNull": [value, None]}, None]}, 1, 0]}
                sort[f"n{j}"] = 1
            sort[key] = -1 if desc else 1
        stages.append({"$project": {"_id": 0, **{k: _wrap(v) for k, v in outputs.items()},
                                    **{k: _wrap(v) for k, v in helpers.items() if not k.startswith("n")}}})
        nulls = {k: v for k, v in helpers.items() if k.startswith("n")}
        if nulls:
            stages.append({"$addFields": nulls})
        if sort:
            stages.append({"$sort": sort})
        offset = _int(tree.args.get("offset"))
        if offset:
            stages.append({"$skip": offset})
        inner_limit = _int(tree.args.get("limit"))
        stages.append({"$limit": min(limit, inner_limit) if inner_limit is not None else limit})
        if helpers:
            stages.append({"$project": {f"c{i}": 1 for i in range(len(bare))}})
        validate(stages)
        return Pipeline(self.collection, stages, names, [f"c{i}" for i in range(len(bare))])

    def resolve(self, node: exp.Expression, bare: list[exp.Expression], names: list[str]) -> exp.Expression:
        """GROUP BY 1 / ORDER BY total → the SELECT expression they refer to."""
        if isinstance(node, exp.Literal) and node.is_int:
            i = int(node.name) - 1
            if not 0 <= i < len(bare):
                raise Unsupported(f"There is no column {i + 1} in the SELECT list.")
            return bare[i]
        if isinstance(node, exp.Column) and not node.table and node.name in names \
                and node.name.lower() not in self.columns:
            return bare[names.index(node.name)]
        if isinstance(node, exp.Column) and not node.table and node.name in names:
            i = names.index(node.name)
            if not isinstance(bare[i], exp.Column) or bare[i].name.lower() != node.name.lower():
                return bare[i]           # an alias that shadows a column name: the alias wins
        return node


class _ungrouped:
    """Inside an aggregate, columns are read from the documents, not the group."""
    def __init__(self, b: _Builder):
        self.b = b

    def __enter__(self):
        self.saved = self.b.grouped
        self.b.grouped = False

    def __exit__(self, *exc):
        self.b.grouped = self.saved


def _wrap(v):
    # A plain string in $project would be read as "include this field"; numbers as 1/0 flags
    if isinstance(v, (int, float, bool)) or v is None:
        return {"$literal": v}
    return v


def _output_name(node: exp.Expression, i: int) -> str:
    if isinstance(node, exp.Alias):
        return node.alias
    if isinstance(node, exp.Column):
        return node.name
    if isinstance(node, AGGS):
        return type(node).__name__.lower()
    return "?column?" if i == 0 else f"?column?{i}"


def _like_to_regex(pattern: str) -> str:
    out = "".join(".*" if ch == "%" else "." if ch == "_" else re.escape(ch) for ch in pattern)
    return f"^{out}$"


def _date_literal(text: str) -> dt.datetime:
    try:
        d = dt.datetime.fromisoformat(text.strip())
    except ValueError:
        raise Unsupported(f"'{text}' isn't a date pamoq can read; use YYYY-MM-DD.") from None
    return d.astimezone(dt.UTC).replace(tzinfo=None) if d.tzinfo else d
