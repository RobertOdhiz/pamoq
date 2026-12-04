"""Put misplaced values back where they belong, using the patterns in each column.

Spreadsheets kept by hand drift: a row gets pasted one column to the right, or an order number lands
in the product column. pamoq learns each column's dominant pattern (phone, date, number, code, email,
link, text) and then:

  1. shifts a whole row left or right when that makes clearly more of its values fit their columns;
  2. moves a single stray value into the one empty column of that row whose pattern it matches.

It never guesses: a value moves only when exactly one place fits, and every move is recorded so the
user can see it (and turn cleaning off for that column).
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache

from pamoq.cleaning import NUMERIC_DATE, PLACEHOLDERS, parse_date_flexible, parse_number

DOMINANT_SHARE = 0.6     # share of a column's values that must share a pattern
MIN_VALUES = 5           # columns with fewer values have no reliable pattern
MAX_SHIFT = 3
STRONG = {"phone", "email", "url", "date", "number", "code"}   # text is too common to move on its own

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.IGNORECASE)
URL = re.compile(r"^(https?://|www\.)\S+$", re.IGNORECASE)
PHONE = re.compile(r"^\+?[\d\s\-()]{9,18}$")
CODE = re.compile(r"^#?(?=[A-Za-z0-9\-_/]*\d)(?=[A-Za-z0-9\-_/]*[A-Za-z])[A-Za-z0-9\-_/]{3,24}$")


@lru_cache(maxsize=65_536)
def kind(v: str | None) -> str:
    """The pattern a single value has. Cached: real sheets repeat the same values (cities, products,
    dates) thousands of times, and every row is checked at several shifts."""
    if v is None:
        return "empty"
    s = v.strip()
    if not s or s.lower() in PLACEHOLDERS:
        return "empty"
    if EMAIL.match(s):
        return "email"
    if URL.match(s):
        return "url"
    if PHONE.match(s):
        digits = re.sub(r"\D", "", s)
        if 9 <= len(digits) <= 13 and (s.startswith(("+", "0")) or digits.startswith("254") or len(digits) >= 10) \
                and not NUMERIC_DATE.match(s):
            return "phone"
    if NUMERIC_DATE.match(s) or (len(s) >= 8 and parse_date_flexible(s, True) is not None):
        return "date"
    if parse_number(s) is not None:
        return "number"
    if CODE.match(s):
        return "code"
    return "text"


@dataclass
class Move:
    row: int
    source: str          # column name the value came from
    target: str          # column name it moved to
    value: str


@dataclass
class Realigned:
    columns: dict[str, list]                       # new values per column
    moves: list[Move] = field(default_factory=list)
    shifted_rows: int = 0
    patterns: dict[str, str] = field(default_factory=dict)   # column → dominant pattern


def dominant_patterns(columns: dict[str, list]) -> dict[str, str]:
    out = {}
    for name, values in columns.items():
        kinds = Counter(k for k in map(kind, values) if k != "empty")
        total = sum(kinds.values())
        if total >= MIN_VALUES:
            top, n = kinds.most_common(1)[0]
            if n / total >= DOMINANT_SHARE:
                out[name] = top
    return out


def realign(columns: dict[str, list]) -> Realigned:
    names = list(columns)
    data = {n: list(v) for n, v in columns.items()}
    patterns = dominant_patterns(data)
    result = Realigned(columns=data, patterns=patterns)
    if len(patterns) < 2:
        return result
    height = len(next(iter(data.values()), []))
    width = len(names)

    def fits(cells: list[str | None], shift: int) -> tuple[int, int] | None:
        """(values fitting their column, values landing in a patterned column), or None if a value
        would fall off the edge."""
        good = scored = 0
        for i, v in enumerate(cells):
            k = kind(v)
            if k == "empty":
                continue
            j = i + shift
            if not 0 <= j < width:
                return None
            p = patterns.get(names[j])
            if p:
                scored += 1
                good += p == k
        return good, scored

    for r in range(height):
        cells = [data[n][r] for n in names]
        now = fits(cells, 0)
        if not now or now[1] < 2 or now[0] >= now[1] - 1:
            continue
        best = None
        for s in [x for x in range(-MAX_SHIFT, MAX_SHIFT + 1) if x]:
            f = fits(cells, s)
            if f and f[0] >= now[0] + 2 and f[0] >= 0.8 * f[1] and (not best or f[0] > best[1][0]):
                best = (s, f)
        if not best:
            continue
        s = best[0]
        shifted = [None] * width
        for i, v in enumerate(cells):
            if kind(v) != "empty":
                shifted[i + s] = v
        for i, n in enumerate(names):
            if shifted[i] != cells[i] and kind(cells[i]) != "empty":
                result.moves.append(Move(r, n, names[i + s], cells[i]))
            data[n][r] = shifted[i]
        result.shifted_rows += 1

    # Single stray values: into the one empty column of that row whose pattern they match
    by_pattern: dict[str, list[str]] = {}
    for n, p in patterns.items():
        by_pattern.setdefault(p, []).append(n)
    for r in range(height):
        misfits = Counter(kind(data[n][r]) for n in names
                          if patterns.get(n) and kind(data[n][r]) in STRONG and kind(data[n][r]) != patterns[n])
        if misfits and misfits.most_common(1)[0][1] >= 3:
            continue              # a pasted run of codes or numbers, not one stray value: leave the row alone
        for n in names:
            v = data[n][r]
            k = kind(v)
            if k not in STRONG or patterns.get(n) in (None, k):
                continue
            if patterns[n] == "text" and k in ("number", "code"):
                continue          # product names like "Combo 2" or "500ml" read as codes/numbers
            targets = [t for t in by_pattern.get(k, []) if t != n and kind(data[t][r]) == "empty"]
            if len(targets) == 1:
                data[targets[0]][r], data[n][r] = v, None
                result.moves.append(Move(r, n, targets[0], v))
    return result
