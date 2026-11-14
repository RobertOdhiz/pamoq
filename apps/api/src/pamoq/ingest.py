"""Reading uploaded files, guessing column types, and loading them into a tenant schema.

Kept free of web concerns so it can be unit-tested and reused by connectors later.
"""

import io
import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path

import polars as pl
from psycopg import AsyncConnection, sql

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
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
    if len(data) > MAX_UPLOAD_BYTES:
        raise IngestError("This file is larger than 50 MB. Try splitting it, or connect the source directly.")
    if not data.strip():
        raise IngestError("This file is empty.")
    try:
        if ext in {".xlsx", ".xls"}:
            df = pl.read_excel(io.BytesIO(data), infer_schema_length=10_000)
        else:
            sep = "\t" if ext == ".tsv" else _sniff_separator(data)
            df = pl.read_csv(io.BytesIO(data), separator=sep, infer_schema_length=10_000,
                             try_parse_dates=True, encoding="utf8-lossy", truncate_ragged_lines=True)
    except IngestError:
        raise
    except Exception as e:  # polars raises many exception types for malformed files
        raise IngestError(f"We couldn't read this file. Is it a valid CSV/Excel file? ({e.__class__.__name__})") from e
    df = df.select([c for c in df.columns if not df[c].is_null().all()])  # drop fully empty columns
    df = df.filter(~pl.all_horizontal(pl.all().is_null()))  # drop fully empty rows
    if df.width == 0 or df.height == 0:
        raise IngestError("We couldn't find any data in this file.")
    return df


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
