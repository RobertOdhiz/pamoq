"""Tidies uploaded data and records every change, so users can review (and undo) each fix.

Only safe, reversible-by-the-user fixes on text columns: trimming, placeholder → empty, numbers and
dates stored as text, yes/no values, and inconsistent spelling of the same category. Nothing is
applied silently: each column reports its steps and which cells changed.
"""

import datetime as dt
import re
from collections import Counter
from dataclasses import asdict, dataclass, field

import polars as pl

PLACEHOLDERS = {"", "n/a", "na", "n.a.", "-", "--", "—", "null", "none", "nil", "#n/a", "nan",
                "?", "missing", "not available", "#value!", "#ref!", "#div/0!"}
CURRENCY = (r"(?:kes|kshs?|ngn|zar|ghs|gh₵|ugx|tzs|rwf|etb|egp|mad|xof|xaf|usd|eur|gbp|"
            r"r|\$|€|£|₦|₵|ksh\.)")
NUMBER_RE = re.compile(rf"^\(?\s*-?\s*{CURRENCY}?\s*-?\s*([\d.,\s'_]+)\s*{CURRENCY}?\s*(%)?\s*\)?$",
                       re.IGNORECASE)
BOOLEANS = {"yes": True, "y": True, "true": True, "t": True, "1": True,
            "no": False, "n": False, "false": False, "f": False, "0": False}
DATE_FORMATS_DAYFIRST = ["%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y"]
DATE_FORMATS_MONTHFIRST = ["%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y"]
DATE_FORMATS_OTHER = ["%Y-%m-%d", "%Y/%m/%d", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y",
                      "%d-%b-%Y", "%d-%b-%y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S",
                      "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M"]
CONVERT_THRESHOLD = 0.9          # share of non-empty values that must parse to convert a column
MAX_CATEGORY_VARIANTS = 200      # only unify spelling on category-like columns


@dataclass
class Step:
    kind: str           # moved | trim | placeholders | numbers | dates | booleans | spelling
    description: str
    cells: int
    examples: list = field(default_factory=list)   # [{row, before, after}], the exact cells changed


MAX_EXAMPLES = 100


def _examples(before: list, after: list) -> list[dict]:
    out = []
    for i, (a, b) in enumerate(zip(before, after, strict=True)):
        if _differs(a, b):
            out.append({"row": i, "before": _json(a), "after": _json(b)})
            if len(out) >= MAX_EXAMPLES:
                break
    return out


@dataclass
class ColumnCleaning:
    steps: list[Step] = field(default_factory=list)
    suggested_type: str | None = None   # type after cleaning, if it changed
    changed: list[bool] = field(default_factory=list)   # per row

    @property
    def changed_cells(self) -> int:
        return sum(self.changed)

    def summary(self) -> dict:
        return {"steps": [asdict(s) for s in self.steps], "changed_cells": self.changed_cells,
                "suggested_type": self.suggested_type}


def parse_number(text: str) -> float | None:
    s = text.strip()
    m = NUMBER_RE.match(s)
    if not m:
        return None
    digits = m.group(1).replace(" ", "").replace("'", "").replace("_", "")
    # 1,234.56 / 1.234,56 / 1234,56: the last separator followed by 1–2 digits is the decimal mark
    if "," in digits and "." in digits:
        if digits.rfind(",") > digits.rfind("."):
            digits = digits.replace(".", "").replace(",", ".")
        else:
            digits = digits.replace(",", "")
    elif "," in digits:
        head, _, tail = digits.rpartition(",")
        digits = digits.replace(",", "") if len(tail) == 3 or head.count(",") else f"{head}.{tail}"
    try:
        value = float(digits)
    except ValueError:
        return None
    negative = s.startswith("(") and s.endswith(")") or "-" in s.split(m.group(1))[0]
    return -value if negative else value


NUMERIC_DATE = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2}|\d{4})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$")


def date_evidence(values: list[str]) -> tuple[int, int]:
    """(values that can only be day-first, values that can only be month-first)."""
    day = month = 0
    for v in values:
        m = NUMERIC_DATE.match(v.strip())
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            day += a > 12
            month += b > 12
    return day, month


def parse_date_flexible(text: str, day_first: bool) -> dt.datetime | None:
    """Each value on its own: 19/1/2026 is day-first and 11/13/2025 month-first whatever the column
    default; only ambiguous values (11/12/2025) follow the column's majority."""
    s = text.strip()
    m = NUMERIC_DATE.match(s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y += 2000 if y < 100 else 0
        if a > 12:
            day, month = a, b
        elif b > 12:
            month, day = a, b
        else:
            day, month = (a, b) if day_first else (b, a)
        try:
            return dt.datetime(y, month, day, int(m.group(4) or 0), int(m.group(5) or 0), int(m.group(6) or 0))
        except ValueError:
            return None
    if not any(c.isdigit() for c in s):
        return None                     # every date format has a day or a year: skip the slow parsers
    for fmt in DATE_FORMATS_OTHER:
        try:
            return dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _date_order(values: list[str]) -> list[str]:
    """Day-first (the convention across most of Africa and Europe) unless the data says otherwise."""
    for v in values:
        parts = re.split(r"[/\-.]", v.strip())
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            if int(parts[0]) > 12:
                return DATE_FORMATS_DAYFIRST
            if int(parts[1]) > 12:
                return DATE_FORMATS_MONTHFIRST
    return DATE_FORMATS_DAYFIRST


def parse_date(text: str, formats: list[str]) -> dt.datetime | None:
    s = text.strip()
    for fmt in (*formats, *DATE_FORMATS_OTHER):
        try:
            return dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _ratio(parsed: list, present: int) -> float:
    return sum(p is not None for p in parsed) / present if present else 0.0


NEVER_NUMBERS = re.compile(r"phone|mobile|tel\b|msisdn|whatsapp|(^|[\s_])(id|no|code|ref|number)$|account|till|paybill",
                           re.IGNORECASE)


def clean_column(values: list[str | None], name: str = "") -> tuple[list, ColumnCleaning]:
    """Cleans one text column. Returns the new values and what changed."""
    info = ColumnCleaning()
    original = list(values)

    # 1. Extra spaces
    out, trimmed = [], 0
    for v in values:
        if isinstance(v, str):
            t = " ".join(v.split())
            trimmed += t != v
            out.append(t)
        else:
            out.append(v)
    if trimmed:
        info.steps.append(Step("trim", "Removed extra spaces", trimmed,
                               [{"row": i, "before": a, "after": b} for i, (a, b) in enumerate(zip(values, out, strict=True))
                                if isinstance(a, str) and a != b][:MAX_EXAMPLES]))

    # 2. Placeholders such as N/A or "-" mean "no value"
    placeholders = 0
    pre = list(out)
    for i, v in enumerate(out):
        if isinstance(v, str) and v.lower() in PLACEHOLDERS:
            out[i] = None
            placeholders += v != ""
    if placeholders:
        info.steps.append(Step("placeholders", "Treated placeholders like “N/A” and “-” as empty", placeholders,
                               [{"row": i, "before": a, "after": None} for i, (a, b) in enumerate(zip(pre, out, strict=True))
                                if a and b is None][:MAX_EXAMPLES]))

    present = [v for v in out if v is not None]
    before = list(out)

    def changed_since(new: list) -> int:
        return sum(_differs(a, b) for a, b in zip(before, new, strict=True))

    if present:
        numbers = [parse_number(v) if v is not None else None for v in out]
        day_ev, month_ev = date_evidence(present)
        day_first = day_ev >= month_ev   # local convention wins ties
        lowered = {v.lower() for v in present}
        if _ratio([n for n, v in zip(numbers, out, strict=True) if v is not None], len(present)) >= CONVERT_THRESHOLD \
                and not any(re.fullmatch(r"0\d+", v) for v in present) \
                and not NEVER_NUMBERS.search(name):  # phone numbers, IDs, codes stay text
            failed = sum(n is None for n, v in zip(numbers, out, strict=True) if v is not None)
            out = numbers
            whole = all(n is None or float(n).is_integer() for n in out)
            info.suggested_type = "integer" if whole else "decimal"
            desc = "Turned text into numbers (removed currency, commas, % signs)"
            if failed:
                desc += f"; {failed} value{'s' if failed != 1 else ''} couldn't be read and were left empty"
            if n := changed_since(out):  # a tidy column of plain numbers isn't "cleaned"
                info.steps.append(Step("numbers", desc, n, _examples(before, out)))
        elif _ratio([parse_date_flexible(v, day_first) for v in present[:2000]],
                    min(len(present), 2000)) >= CONVERT_THRESHOLD:
            parsed = [parse_date_flexible(v, day_first) if v is not None else None for v in out]
            has_time = any(p is not None and (p.hour or p.minute) for p in parsed)
            out = parsed if has_time else [p.date() if p else None for p in parsed]
            info.suggested_type = "timestamp" if has_time else "date"
            order = "day/month/year" if day_first else "month/day/year"
            if day_ev and month_ev:
                desc = (f"Read text as dates; the column mixes day-first and month-first dates, so each "
                        f"was read on its own ({day_ev} only fit day-first, {month_ev} only month-first; "
                        f"ambiguous ones read {order})")
            else:
                desc = f"Read text as dates ({order})"
            if n := changed_since(out):
                info.steps.append(Step("dates", desc, n, _examples(before, out)))
        elif lowered <= set(BOOLEANS) and len(lowered) >= 2 and len({BOOLEANS[x] for x in lowered}) == 2:
            out = [BOOLEANS[v.lower()] if v is not None else None for v in out]
            info.suggested_type = "boolean"
            if n := changed_since(out):
                info.steps.append(Step("booleans", "Turned yes/no values into true/false", n, _examples(before, out)))
        else:
            # 3. One spelling per category: "nairobi", "NAIROBI" → most common form
            groups: dict[str, Counter] = {}
            for v in present:
                groups.setdefault(v.casefold(), Counter())[v] += 1
            if len(groups) <= MAX_CATEGORY_VARIANTS and len(groups) < len(present):
                canonical = {k: c.most_common(1)[0][0] for k, c in groups.items() if len(c) > 1}
                if canonical:
                    pre = list(out)
                    changed = 0
                    for i, v in enumerate(out):
                        if v is not None and v.casefold() in canonical and v != canonical[v.casefold()]:
                            out[i] = canonical[v.casefold()]
                            changed += 1
                    example = next(iter(canonical.values()))
                    info.steps.append(Step("spelling", f"Made spelling consistent (e.g. “{example}”) "
                                           f"across {len(canonical)} value{'s' if len(canonical) != 1 else ''}", changed,
                                           _examples(pre, out)))

    info.changed = [_differs(a, b) for a, b in zip(original, out, strict=True)]
    return out, info


def _as_text(v) -> str | None:
    """How a value reads to a person, so "1200" and 1200.0 count as the same."""
    if v is None or (isinstance(v, str) and v == ""):
        return None
    if isinstance(v, bool):
        return "Yes" if v else "No"  # how the review shows it, so "Yes" → Yes isn't a change
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(v)
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    return str(v)


def _differs(original, cleaned) -> bool:
    return _as_text(original) != _as_text(cleaned)


@dataclass
class CleanResult:
    df: pl.DataFrame                       # cleaned values (only text columns can change)
    columns: dict[str, ColumnCleaning]     # by original column name
    duplicate_rows: int
    shifted_rows: int = 0
    moved_rows: set = field(default_factory=set)


def clean_frame(df: pl.DataFrame) -> CleanResult:
    from pamoq.realign import realign  # local import: realign builds on this module's parsers

    text_cols = [n for n in df.columns if df[n].dtype == pl.String]
    moved = realign({n: df[n].to_list() for n in text_cols})
    by_col: dict[str, list] = {}
    for m in moved.moves:
        by_col.setdefault(m.source, []).append(m)
        by_col.setdefault(m.target, []).append(m)
    cols, out = {}, {}
    for name in df.columns:
        s = df[name]
        if name in moved.columns:
            raw = s.to_list()
            realigned = moved.columns[name]
            values, info = clean_column(realigned, name)
            if ms := by_col.get(name):
                outgoing = sum(m.source == name for m in ms)
                incoming = len(ms) - outgoing
                parts = ([f"moved {outgoing} value{'s' if outgoing != 1 else ''} that matched another column's pattern out"]
                         if outgoing else []) + \
                        ([f"filled {incoming} empty cell{'s' if incoming != 1 else ''} with values found in the wrong column"]
                         if incoming else [])
                # One line per row: what the cell held before → what it holds now (and where that came from)
                examples, seen_rows = [], set()
                for m in sorted(ms, key=lambda m: (m.row, m.target != name)):
                    if m.row in seen_rows:
                        continue
                    seen_rows.add(m.row)
                    came = next((x.source for x in ms if x.row == m.row and x.target == name), None)
                    went = next((x.target for x in ms if x.row == m.row and x.source == name), None)
                    examples.append({"row": m.row, "before": _json(raw[m.row]), "after": _json(realigned[m.row]),
                                     "from": came, "to": name if came else None, "moved_to": went})
                info.steps.insert(0, Step("moved", "Put misplaced data back: " + "; ".join(parts), len(examples),
                                          examples[:MAX_EXAMPLES]))
            info.changed = [_differs(a, b) for a, b in zip(raw, values, strict=True)]
            out[name] = pl.Series(name, values, strict=False)
            cols[name] = info
        else:
            out[name] = s
            cols[name] = ColumnCleaning(changed=[False] * df.height)
    cleaned = pl.DataFrame(out)
    duplicates = cleaned.height - cleaned.unique(maintain_order=True).height
    return CleanResult(cleaned, cols, duplicates, moved.shifted_rows, {m.row for m in moved.moves})


PREVIEW_ROWS = 20
CHANGED_SAMPLE = 300
PER_COLUMN_SAMPLE = 25


def _json(v):
    if v is None or isinstance(v, (str, int, bool)):
        return v
    if isinstance(v, float):
        return int(v) if v.is_integer() else v
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return str(v)


def preview(raw: pl.DataFrame) -> dict:
    """What the user reviews: cleaned values, the original of every changed cell, per-column steps."""
    from pamoq import ingest  # local import: ingest is the lower-level module

    result = clean_frame(raw)
    base = ingest.describe(raw)
    cleaned_cols = ingest.describe(result.df)
    columns = []
    from pamoq import planner
    detected = planner.detect_roles(result.df)
    for b, c, name in zip(base, cleaned_cols, raw.columns, strict=True):
        info = result.columns[name]
        role = detected.get(name, "ignore")
        columns.append({
            "role": role, "analyse": role in planner.ANALYSE_BY_DEFAULT,
            "name": b.name, "label": b.label, "nulls": c.nulls,
            "original_type": b.type,
            "type": info.suggested_type or c.type,
            "cleaning": info.summary(),
        })

    changed_any = [any(result.columns[n].changed[i] for n in raw.columns) for i in range(raw.height)]

    def row(i: int) -> dict:
        originals = {j: _json(raw[n][i]) for j, n in enumerate(raw.columns) if result.columns[n].changed[i]}
        return {"index": i, "values": [_json(result.df[n][i]) for n in raw.columns], "originals": originals}

    changed_idx = [i for i, ch in enumerate(changed_any) if ch]
    # The sample shows every kind of fix: rows where data was moved first, then up to
    # PER_COLUMN_SAMPLE changed rows for each column, so a column with a few fixes isn't
    # drowned out by one that changed every row (e.g. dates reformatted).
    picked = set(sorted(result.moved_rows)[:CHANGED_SAMPLE // 2])
    for n in raw.columns:
        flags = result.columns[n].changed
        picked.update([i for i in range(raw.height) if flags[i]][:PER_COLUMN_SAMPLE])
    sample = sorted(picked)[:CHANGED_SAMPLE]
    return {
        "row_count": raw.height,
        "columns": columns,
        "rows": [row(i) for i in range(min(PREVIEW_ROWS, raw.height))],
        "changed_rows": [row(i) for i in sample],
        "rows_with_changes": len(changed_idx),
        "duplicate_rows": result.duplicate_rows,
        "shifted_rows": result.shifted_rows,
        "source_names": list(raw.columns),
    }


@dataclass
class ColumnChoice:
    include: bool
    label: str
    type: str
    clean: bool


def prepare(raw: pl.DataFrame, choices: list[ColumnChoice], remove_duplicates: bool):
    """Final table from the raw upload and the user's per-column decisions."""
    from pamoq import ingest

    if len(choices) != raw.width:
        raise ingest.IngestError("Column choices don't match the file.")
    result = clean_frame(raw)
    keep = [(n, ch) for n, ch in zip(raw.columns, choices, strict=True) if ch.include]
    if not keep:
        raise ingest.IngestError("Keep at least one column.")
    df = pl.DataFrame({n: (result.df[n] if ch.clean else raw[n]) for n, ch in keep})
    if remove_duplicates:
        df = df.unique(maintain_order=True)
    taken: set[str] = set()
    columns = []
    for _, ch in keep:
        if ch.type not in ingest.TYPES:
            raise ingest.IngestError(f"Unknown type “{ch.type}”.")
        label = " ".join(ch.label.split())[:100] or "Column"
        columns.append(ingest.Column(name=ingest.safe_identifier(label, taken), label=label, type=ch.type))
    return df, columns


def report(p: dict, source: str, applied: list[bool] | None = None, removed_duplicates: bool = False) -> dict:
    """The cleaning record kept with a dataset, so people can always see what pamoq changed.

    `p` is a preview(); `applied` says which columns' fixes were kept (all, for synced data)."""
    applied = applied or [True] * len(p["columns"])
    cols = [{"label": c["label"], "steps": c["cleaning"]["steps"], "changed_cells": c["cleaning"]["changed_cells"],
             "applied": a}
            for c, a in zip(p["columns"], applied, strict=True) if c["cleaning"]["changed_cells"]]
    return {
        "source": source,
        "row_count": p["row_count"],
        "columns": cols,
        "labels": [c["label"] for c in p["columns"]],
        "source_names": p.get("source_names", []),
        "changed_rows": p["changed_rows"],
        "rows_with_changes": p["rows_with_changes"],
        "duplicate_rows": p["duplicate_rows"],
        "shifted_rows": p.get("shifted_rows", 0),
        "duplicates_removed": removed_duplicates,
    }
