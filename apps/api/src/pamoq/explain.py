"""Why a question couldn't be answered, in words that help the person ask again.

When the checked pipeline gives up, the usual reason is that the data doesn't have what was asked
for (a "country" when only a city is stored), or that it's in another dataset. This compares the
things the question mentions with the dataset's real columns, and with the workspace's other
datasets, and suggests what to try."""

import re

# Things people ask about, with words that name them in column headers
CONCEPTS: dict[str, list[str]] = {
    "country": ["country", "nation"],
    "region": ["region", "province", "county", "state"],
    "city": ["city", "town", "location", "area"],
    "branch": ["branch", "store", "shop", "outlet"],
    "product": ["product", "item", "sku", "article"],
    "category": ["category", "type", "segment"],
    "customer": ["customer", "client", "buyer"],
    "delivery": ["delivery", "delivered", "shipping", "dispatch", "status"],
    "date": ["date", "day", "month", "time", "created", "ordered"],
    "sales": ["sales", "revenue", "amount", "total", "price", "value"],
    "quantity": ["quantity", "qty", "units", "pieces", "count"],
    "payment": ["payment", "paid", "method", "mpesa"],
    "agent": ["agent", "rider", "driver", "staff", "employee"],
}
ASKED = {   # words in a question that point at a concept
    "country": r"countr(y|ies)|nation", "region": r"regions?|provinces?|count(y|ies)|states?",
    "city": r"cit(y|ies)|towns?|locations?", "branch": r"branch(es)?|stores?|shops?|outlets?",
    "product": r"products?|items?|skus?", "category": r"categor(y|ies)",
    "customer": r"customers?|clients?|buyers?", "delivery": r"deliver(y|ies|ed)|shipp(ing|ed)|dispatch",
    "date": r"dates?|daily|weekly|monthly|month|week|year|over time|trend",
    "sales": r"sales|revenue|amounts?|income|earn", "quantity": r"quantit(y|ies)|units|how many sold",
    "payment": r"payments?|paid|m-?pesa", "agent": r"agents?|riders?|drivers?|staff",
}
NEAREST = {"country": ["region", "city"], "region": ["city", "country"], "city": ["region", "branch"],
           "branch": ["city"], "category": ["product"], "delivery": []}


def _columns_for(ds: dict, concept: str) -> list[str]:
    words = CONCEPTS[concept]
    out = []
    for c in ds["columns"]:
        text = f"{c['name']} {c['label']}".lower().replace("_", " ")
        if any(re.search(rf"(^|[^a-z]){w}", text) for w in words):
            out.append(c["label"])
    return out


def explain(question: str, ds: dict | None, others: list[dict]) -> str:
    """A helpful message for a question pamoq couldn't answer from `ds` (None = all datasets)."""
    q = question.lower()
    asked = [k for k, rx in ASKED.items() if re.search(rf"\b({rx})\b", q)]
    scope = [ds] if ds else others
    missing = [k for k in asked if not any(_columns_for(d, k) for d in scope)]
    if not missing:
        return ("pamoq couldn't produce a checked answer. Try naming the columns you mean "
                "(they're listed in the Columns tab), or ask something simpler first.")
    where = f"“{ds['name']}”" if ds else "None of your datasets"
    parts = [f"{where} {'has' if ds else 'have'} no {' or '.join(missing)} column{'s' if len(missing) > 1 else ''}"]
    # The nearest thing this dataset does have (a city when a country was asked for)
    swap: dict[str, str] = {}
    for m in missing:
        for k in NEAREST.get(m, []):
            cols = [c for d in scope for c in _columns_for(d, k)]
            if cols:
                swap[m] = cols[0]
                parts[0] += f"; the nearest is {cols[0]}"
                break
    parts[0] += "."
    # Another dataset in the workspace that has everything that's missing
    if ds:
        for other in others:
            if str(other["id"]) != str(ds["id"]) and all(_columns_for(other, m) for m in missing):
                found = ", ".join(_columns_for(other, m)[0] for m in missing)
                parts.append(f"“{other['name']}” has {found}: open it to ask there.")
                break
    if swap:
        rest = [k for k in asked if k not in missing]
        terms = rest + [swap[m] for m in missing if m in swap]
        parts.append(f"Or ask using what's here, e.g. “{' by '.join(terms)}”.")
    return " ".join(parts)


def substitutions(question: str, scope: list[dict]) -> list[tuple[str, str]]:
    """(asked, used instead) for things the question names that the data doesn't have but has
    something close to, e.g. [("country", "city")]. Answers that rely on such a stand-in say so."""
    q = question.lower()
    out = []
    for k, rx in ASKED.items():
        if not re.search(rf"\b({rx})\b", q) or any(_columns_for(d, k) for d in scope):
            continue
        for near in NEAREST.get(k, []):
            cols = [c for d in scope for c in _columns_for(d, near)]
            if cols:
                out.append((k, cols[0]))
                break
    return out


def substitution_note(question: str, scope: list[dict]) -> str | None:
    subs = substitutions(question, scope)
    if not subs:
        return None
    return " ".join(f"This data has no {asked} column, so the answer uses “{used}” instead." for asked, used in subs)
