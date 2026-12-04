"""Reading uploaded files, guessing column types, and loading them into a tenant schema.

Kept free of web concerns so it can be unit-tested and reused by connectors later.
"""

import csv
import io
import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path

import polars as pl
from psycopg import AsyncConnection, sql

MAX_UPLOAD_BYTES = 50 * 1024 * 1024     # the most any install accepts (the web proxy buffers up to 52 MB)


def max_upload_bytes() -> int:
    """This install's limit (MAX_UPLOAD_MB): small servers lower it, since reading and cleaning a
    file takes roughly 30 times its size in memory for a moment."""
    from pamoq.config import get_settings
    return min(MAX_UPLOAD_BYTES, get_settings().max_upload_mb * 1024 * 1024)
PREVIEW_ROWS = 20
SUPPORTED = {".csv", ".tsv", ".txt", ".xlsx", ".xls"}

# Friendly type names shown to users → Postgres type + polars cast target
TYPES: dict[str, tuple[str, pl.DataType]] = {
    "text": ("text", pl.String()),
    "integer": ("bigint", pl.Int64()),
    "decimal": ("double precision", pl.Float64()),
    "boolean": ("boolean", pl.Boolean()),
    "date": ("date", pl.Date()),
    "timestamp": ("timestamp", pl.Datetime()),
}


class IngestError(ValueError):
    """A problem with the user's file, worded for the user."""


@dataclass
class Column:
    name: str       # safe SQL identifier
    label: str      # original header, shown to the user
    type: str       # one of TYPES
    nulls: int = 0

    def dict(self) -> dict:
        return asdict(self)


def friendly_type(dtype: pl.DataType) -> str:
    if dtype.is_integer():
        return "integer"
    if dtype.is_float() or dtype.is_decimal():
        return "decimal"
    if dtype == pl.Boolean:
        return "boolean"
    if dtype == pl.Date:
        return "date"
    if isinstance(dtype, pl.Datetime):
        return "timestamp"
    return "text"


def safe_identifier(label: str, taken: set[str], fallback: str = "column") -> str:
    """'Total Revenue (€)' → 'total_revenue', unique within `taken`, valid in Postgres."""
    ascii_ = unicodedata.normalize("NFKD", str(label)).encode("ascii", "ignore").decode()
    name = re.sub(r"[^a-z0-9]+", "_", ascii_.lower()).strip("_") or fallback
    if name[0].isdigit():
        name = f"{fallback}_{name}"
    name = name[:55]
    candidate, n = name, 2
    while candidate in taken:
        candidate, n = f"{name}_{n}", n + 1
    taken.add(candidate)
    return candidate


def read_file(filename: str, data: bytes) -> pl.DataFrame:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise IngestError("pamoq can read CSV and Excel files (.csv, .tsv, .xlsx, .xls).")
    limit = max_upload_bytes()
    if len(data) > limit:
        raise IngestError(f"This file is larger than {limit // 2**20} MB. Try splitting it, or connect the source directly.")
    if not data.strip():
        raise IngestError("This file is empty.")
    try:
        if ext in {".xlsx", ".xls"}:
            df = pl.read_excel(io.BytesIO(data), infer_schema_length=10_000,
                               read_options={"header_row": _excel_header_row(data)})
        else:
            sep = "\t" if ext == ".tsv" else _sniff_separator(data)
            head = data[:50_000].decode("utf-8", "ignore").splitlines()[:HEADER_SCAN]
            skip = header_row(list(csv.reader(head, delimiter=sep)))
            # Dates stay text here: pamoq's cleaning reads them day-first (the local convention)
            # rather than letting the parser guess between 01/02 = 1 Feb and 2 Jan.
            opts = {"separator": sep, "encoding": "utf8-lossy", "truncate_ragged_lines": True, "skip_rows": skip}
            df = pl.read_csv(io.BytesIO(data), infer_schema_length=10_000, **opts)
            df = _keep_leading_zeros(df, pl.read_csv(io.BytesIO(data), infer_schema=False, **opts))
    except IngestError:
        raise
    except Exception as e:  # polars raises many exception types for malformed files
        raise IngestError(f"We couldn't read this file. Is it a valid CSV/Excel file? ({e.__class__.__name__})") from e
    df = df.select([c for c in df.columns if not df[c].is_null().all()])  # drop fully empty columns
    df = df.filter(~pl.all_horizontal(pl.all().is_null()))  # drop fully empty rows
    if df.width == 0 or df.height == 0:
        raise IngestError("We couldn't find any data in this file.")
    return expand_json_columns(df)


JSON_SHARE = 0.9          # share of a column's values that must be JSON objects
JSON_KEY_SHARE = 0.2      # a key must appear in this share of rows to become a column
JSON_MAX_KEYS = 30


def expand_json_columns(df: pl.DataFrame) -> pl.DataFrame:
    """Columns holding JSON objects as text ({"city": "Juba", "productName": …}) become real columns,
    one per common key, named "<key> (<column>)" and placed right after the original. The original
    column is kept, so nothing is lost. Nested values stay as JSON text."""
    import json

    out = df
    for name in df.columns:
        if df[name].dtype != pl.String:
            continue
        values = df[name].to_list()
        present = [v for v in values if v and v.strip()]
        if len(present) < 3 or not all(v.lstrip().startswith("{") for v in present[:50]):
            continue
        parsed = []
        for v in values:
            try:
                obj = json.loads(v) if v and v.strip() else None
            except (ValueError, TypeError):
                obj = None
            parsed.append(obj if isinstance(obj, dict) else None)
        objects = [p for p in parsed if p is not None]
        if len(objects) < JSON_SHARE * len(present):
            continue
        counts: dict[str, int] = {}
        for o in objects:
            for k in o:
                counts[k] = counts.get(k, 0) + 1
        keys = [k for k, n in sorted(counts.items(), key=lambda kv: -kv[1])
                if n >= JSON_KEY_SHARE * len(objects)][:JSON_MAX_KEYS]
        taken = set(out.columns)
        new_cols = []
        for k in keys:
            col = f"{k} ({name})"
            while col in taken:
                col += "_"
            taken.add(col)
            cells = []
            for p in parsed:
                v = None if p is None else p.get(k)
                cells.append(None if v is None or v == "" else
                             json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v))
            new_cols.append(pl.Series(col, cells, dtype=pl.String))
        if new_cols:
            at = out.columns.index(name) + 1
            out = out.select(out.columns[:at]).hstack(new_cols).hstack(out.select(out.columns[at:]))
    return out


HEADER_SCAN = 30          # rows looked at to find where the table starts


def header_row(rows: list[list]) -> int:
    """Where the table's header is. Exports often start with a title block: an M-Pesa statement
    lists the organisation, short code and period first, bank exports the account details. The
    header is the first row nearly as wide as the widest row near the top; a file without a title
    block gives 0."""
    filled = [sum(1 for v in r if v is not None and str(v).strip()) for r in rows]
    widest = max(filled, default=0)
    if widest < 3:
        return 0
    for i, n in enumerate(filled):
        if n >= 0.8 * widest:
            return i
    return 0


def _excel_header_row(data: bytes) -> int:
    """header_row() for a workbook's first sheet, as a sheet row number. Reading without a header
    drops blank rows, so the row is found again by its contents (blank rows above it shift it)."""
    top = pl.read_excel(io.BytesIO(data), has_header=False, read_options={"n_rows": HEADER_SCAN})
    rows = [[None if v is None else str(v) for v in r] for r in top.rows()]
    skip = header_row(rows)
    if not skip:
        return 0
    wanted = [v for v in rows[skip] if v]
    for row in range(skip, skip + HEADER_SCAN):
        cols = pl.read_excel(io.BytesIO(data), read_options={"header_row": row, "n_rows": 1}).columns
        if [c for c in cols if not c.startswith("__UNNAMED__")][:len(wanted)] == wanted:
            return row
    return 0


def _keep_leading_zeros(typed: pl.DataFrame, raw: pl.DataFrame) -> pl.DataFrame:
    """Phone numbers, IDs and codes like 0712345678 must stay text: as numbers they lose the 0."""
    fixes = [raw[c] for c in typed.columns
             if typed[c].dtype.is_numeric() and raw[c].str.contains(r"^\s*0\d").any()]
    return typed.with_columns(fixes) if fixes else typed


def _sniff_separator(data: bytes) -> str:
    head = data[:20_000].decode("utf-8", "ignore").splitlines()[:20]
    counts = {s: sum(line.count(s) for line in head) for s in (",", ";", "\t", "|")}
    return max(counts, key=counts.get)


def describe(df: pl.DataFrame) -> list[Column]:
    taken: set[str] = set()
    return [
        Column(name=safe_identifier(c, taken), label=str(c), type=friendly_type(df[c].dtype),
               nulls=df[c].null_count())
        for c in df.columns
    ]


def apply_types(df: pl.DataFrame, columns: list[Column]) -> tuple[pl.DataFrame, dict[str, int]]:
    """Rename to safe names and cast to the chosen types.

    Values that can't be converted become empty; returns how many per column so the UI can warn.
    """
    if len(columns) != df.width:
        raise IngestError("Column list doesn't match the file.")
    out, failed = {}, {}
    for src, col in zip(df.columns, columns, strict=True):
        if col.type not in TYPES:
            raise IngestError(f"Unknown type '{col.type}' for column '{col.label}'.")
        series = df[src]
        target = TYPES[col.type][1]
        if series.dtype == target:
            cast = series
        elif col.type in ("date", "timestamp") and series.dtype == pl.String:
            cast = series.str.to_datetime(strict=False)
            cast = cast.dt.date() if col.type == "date" else cast
        elif col.type == "boolean" and series.dtype == pl.String:
            lowered = series.str.strip_chars().str.to_lowercase()
            cast = (pl.when(lowered.is_in(["true", "yes", "y", "1"])).then(True)
                    .when(lowered.is_in(["false", "no", "n", "0"])).then(False)
                    .otherwise(None))
            cast = pl.select(cast).to_series()
        else:
            cast = series.cast(target, strict=False)
        lost = cast.null_count() - series.null_count()
        if lost > 0:
            failed[col.label] = lost
        out[col.name] = cast
    return pl.DataFrame(out), failed


def preview(df: pl.DataFrame) -> dict:
    head = df.head(PREVIEW_ROWS)
    return {
        "row_count": df.height,
        "columns": [c.dict() for c in describe(df)],
        "rows": [[_jsonable(v) for v in row] for row in head.iter_rows()],
    }


def _jsonable(v):
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    return str(v)


async def load_table(conn: AsyncConnection, *, schema: str, owner_role: str, table: str,
                     df: pl.DataFrame, columns: list[Column], replace: bool = False) -> int:
    """Create `schema.table` owned by the tenant's loader role and COPY the rows in.

    Runs as the tenant role (SET ROLE), so the table gets the tenant's default privileges
    and the loader can't touch anything outside its own schema.
    """
    defs = sql.SQL(", ").join(
        sql.SQL("{} {}").format(sql.Identifier(c.name), sql.SQL(TYPES[c.type][0])) for c in columns
    )
    target = sql.Identifier(schema, table)
    async with conn.transaction():
        await conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(owner_role)))
        if replace:
            await conn.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(target))
        await conn.execute(sql.SQL("CREATE TABLE {} ({})").format(target, defs))
        cols = sql.SQL(", ").join(sql.Identifier(c.name) for c in columns)
        async with conn.cursor().copy(sql.SQL("COPY {} ({}) FROM STDIN").format(target, cols)) as cp:
            for row in df.iter_rows():
                await cp.write_row(row)
    return df.height
