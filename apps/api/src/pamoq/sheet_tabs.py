"""Which tabs of a spreadsheet hold data worth analysing, and which belong together.

A tab is relevant when it looks like a table: a header row, at least two columns and a few rows of
values that fill most of the grid. Empty tabs, notes and instructions (long text in one column), tiny
lookup lists and charts-only tabs are left out, each with a reason the person can read and overrule.
Tabs with the same columns (one tab per month, per branch…) can be combined into one dataset with a
column saying which tab each row came from.
"""

import re
from dataclasses import dataclass, field

MIN_ROWS = 3
MIN_COLS = 2
MIN_FILL = 0.2
NOTES_TEXT = 60                     # average characters per cell that reads like prose
NOTES_MAX_COLS = 3                  # …in a tab this narrow
SIDE_TITLES = re.compile(r"\b(read ?me|instructions?|notes?|help|guide|lookup|settings|config|template|"
                         r"dropdowns?|lists?|archive|old|backup|draft|test|scratch)\b", re.IGNORECASE)
TAB_COLUMN = "Sheet tab"


@dataclass
class TabInfo:
    gid: int
    title: str
    hidden: bool
    header: list[str]
    data_rows: int                  # rows with values below the header (capped by the preview)
    columns: int
    fill: float
    relevant: bool
    reason: str
    group: str | None = None        # tabs with identical columns share a group key
    more: bool = False              # the preview hit its limit: there are more rows
    header_row: int = 0
    sample: list[list[str]] = field(default_factory=list)

    def public(self) -> dict:
        return {"gid": self.gid, "title": self.title, "hidden": self.hidden, "header": self.header[:8],
                "rows": self.data_rows, "more": self.more, "columns": self.columns,
                "fill": round(self.fill, 2), "relevant": self.relevant, "reason": self.reason,
                "group": self.group}


def _filled(row: list) -> int:
    return sum(1 for v in row if str(v).strip())


def find_header(rows: list[list]) -> int:
    """Index of the header row: the first of the top rows with at least two filled cells (titles and
    blank lines above a table are skipped)."""
    for i, r in enumerate(rows[:10]):
        if _filled(r) >= MIN_COLS:
            return i
    return 0


def assess(gid: int, title: str, hidden: bool, rows: list[list], preview_limit: int = 500) -> TabInfo:
    if not rows or not any(_filled(r) for r in rows):
        return TabInfo(gid, title, hidden, [], 0, 0, 0.0, False, "Empty")
    h = find_header(rows)
    header = [str(v).strip() for v in rows[h]]
    cols = [i for i, v in enumerate(header) if v]
    data = [r for r in rows[h + 1:] if _filled(r) >= 1]
    cells = sum(1 for r in data for i in cols if i < len(r) and str(r[i]).strip())
    fill = cells / max(len(data) * max(len(cols), 1), 1)
    text = [str(r[i]) for r in data[:100] for i in cols if i < len(r) and str(r[i]).strip()]
    avg_len = sum(len(t) for t in text) / max(len(text), 1)
    info = TabInfo(gid, title, hidden, [header[i] for i in cols], len(data), len(cols), fill, True, "Has data",
                   more=len(rows) >= preview_limit, header_row=h, sample=[[str(v) for v in r] for r in data[:3]])
    if len(cols) < MIN_COLS:
        info.relevant, info.reason = False, "Only one column: looks like a list or notes"
    elif not data:
        info.relevant, info.reason = False, "Headers only, no data yet"
    elif len(data) < MIN_ROWS:
        info.relevant, info.reason = False, f"Only {len(data)} row{'s' if len(data) != 1 else ''} of data"
    elif avg_len > NOTES_TEXT and len(cols) <= NOTES_MAX_COLS:
        # Prose in one or two columns is notes; a wide table with a description column is still data
        info.relevant, info.reason = False, "Mostly long text: looks like notes or instructions"
    elif fill < MIN_FILL:
        info.relevant, info.reason = False, f"Mostly empty ({round(fill * 100)}% of cells filled)"
    elif SIDE_TITLES.search(title) and len(data) < 30:
        info.relevant, info.reason = False, "Looks like a helper tab (by its name and size)"
    elif hidden:
        info.reason = "Has data (hidden in Google Sheets)"
    return info


def group_key(header: list[str]) -> str:
    return "|".join(re.sub(r"[^a-z0-9]", "", h.lower()) for h in header)


def assess_all(tabs: list[dict]) -> list[TabInfo]:
    """tabs: [{gid, title, hidden, rows}] as google.list_tabs returns them."""
    infos = [assess(t["gid"], t["title"], t["hidden"], t["rows"]) for t in tabs]
    by_key: dict[str, list[TabInfo]] = {}
    for i in infos:
        if i.relevant:
            by_key.setdefault(group_key(i.header), []).append(i)
    for key, members in by_key.items():
        if len(members) > 1:
            for m in members:
                m.group = key
    return infos


@dataclass
class Plan:
    """What a sync loads: each item is one dataset made of one or more tabs."""
    items: list[tuple[str, list[TabInfo]]]      # (dataset label, tabs)


def plan(infos: list[TabInfo], setting: dict, linked_gid: int | None) -> Plan:
    """setting: {"mode": "auto" | "pick" | "link", "gids": [...], "combine": bool}.
    auto = every relevant tab, re-checked on every sync (new month tabs are picked up)."""
    mode = setting.get("mode", "link")
    if mode == "pick":
        wanted = set(setting.get("gids") or [])
        chosen = [i for i in infos if i.gid in wanted]
    elif mode == "auto":
        chosen = [i for i in infos if i.relevant]
    else:
        chosen = [next((i for i in infos if i.gid == linked_gid), infos[0])] if infos else []
    if not chosen:
        return Plan([])
    if not setting.get("combine", True) or mode == "link":
        return Plan([(i.title, [i]) for i in chosen])
    groups: dict[str, list[TabInfo]] = {}
    order: list[str] = []
    for i in chosen:
        key = group_key(i.header) if i.header else f"#{i.gid}"
        if key not in groups:
            order.append(key)
        groups.setdefault(key, []).append(i)
    items = []
    for key in order:
        tabs = groups[key]
        label = tabs[0].title if len(tabs) == 1 else (
            f"{tabs[0].title} – {tabs[-1].title} ({len(tabs)} tabs)" if len(tabs) > 2 else f"{tabs[0].title} + {tabs[1].title}")
        items.append((label, tabs))
    return Plan(items)


def combine(parts: list[tuple[TabInfo, list[list]]]) -> list[list]:
    """Rows of several same-shaped tabs → one table with a "Sheet tab" column first. Header rows and the
    title rows above them are dropped from every tab; columns follow the first tab's header."""
    if len(parts) == 1:
        info, rows = parts[0]
        return rows[find_header(rows):]
    _, first_rows = parts[0]
    h0 = find_header(first_rows)
    header = [str(v).strip() for v in first_rows[h0]]
    keep = [i for i, v in enumerate(header) if v]
    out = [[TAB_COLUMN] + [header[i] for i in keep]]
    for info, rows in parts:
        h = find_header(rows)
        own = [str(v).strip() for v in rows[h]] if rows else []
        index = {group_key([v]): j for j, v in enumerate(own) if v}
        for r in rows[h + 1:]:
            if not _filled(r):
                continue
            vals = []
            for i in keep:
                j = index.get(group_key([header[i]]), i)
                vals.append(r[j] if j < len(r) else "")
            out.append([info.title] + vals)
    return out
