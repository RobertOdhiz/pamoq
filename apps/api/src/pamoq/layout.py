"""Apply a person's dashboard layout: their order, sizes, hidden cards and chart choices.

Starter cards get a stable id from their query, so a layout survives page loads and syncs; after a
rebuild, cards with new queries simply appear at the end in pamoq's order."""

import hashlib


def card_id(sql_text: str) -> str:
    return "c" + hashlib.sha1(sql_text.encode()).hexdigest()[:12]


def apply(cards: list[dict], layout: dict | None) -> list[dict]:
    """cards: [{id, chart, width, ...}] in pamoq's order. Returns them in the person's order, each with
    its view (chart, x, y), width and a `hidden` flag (hidden cards are kept so they can be shown again)."""
    layout = layout or {}
    overrides = layout.get("cards") or {}
    rank = {cid: i for i, cid in enumerate(layout.get("order") or [])}
    out = []
    for i, c in enumerate(cards):
        o = overrides.get(c["id"]) or {}
        view = {**(c.get("view") or {}), **{k: o[k] for k in ("chart", "x", "y") if o.get(k)}}
        out.append({**c, "title": o.get("title") or c.get("title"), "custom_title": o.get("title"), "chart": view.get("chart") or c["chart"], "x": view.get("x"), "y": view.get("y"),
                    "width": o.get("width") or c["width"], "hidden": bool(o.get("hidden")),
                    "_rank": rank.get(c["id"], len(rank) + i)})
    out.sort(key=lambda c: c["_rank"])
    for c in out:
        c.pop("_rank")
    return out
