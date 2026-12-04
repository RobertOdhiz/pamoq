"""Change the dashboard by asking: "add a chart of orders per status", "remove the payment method
chart", "make sales over time a bar chart", "move sales by branch to the top".

The model only proposes actions against the cards it is shown (by id); code validates every action
and applies it to the saved layout, so a misread can never touch anything else. Adding a chart runs
the normal checked question pipeline and pins the answer.
"""

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from pamoq import ask
from pamoq.config import Settings

ChartKind = Literal["number", "bar", "line", "pie", "table"]

SIZE_WORDS = {"quarter": "small", "half": "medium", "full": "large"}
CHART_WORDS: dict[str, ChartKind] = {
    "pie": "pie", "donut": "pie", "share": "pie", "bar": "bar", "column chart": "bar", "line": "line",
    "trend": "line", "table": "table", "number": "number", "single number": "number", "kpi": "number",
}
# Asking for a chart type inside an ordinary question: "… as a pie chart", "show it in a table"
REQUESTED_CHART = re.compile(
    r"\b(?:as|in|into|with|using|on)\s+(?:a|an|the)?\s*(pie|donut|bar|column|line|table|single number|number)"
    r"(?:\s+(?:chart|graph|plot))?\b|\b(pie|donut|bar|line)\s+(?:chart|graph)\b", re.IGNORECASE)
PIN = re.compile(r"\b(add|pin|put|save|keep|place|include)\b[^.?!]{0,60}\b(dashboard|board)\b|\bpin (it|this|that)\b|"
                 r"\b(on|to|onto|in|into) (my|the|our) (dashboard|board)\b", re.IGNORECASE)

# Polite openings people put before what they want: "can you…", "please…", "I'd like you to…"
POLITE = re.compile(
    r"^\s*(?:(?:hey|hi|ok|okay|so)\b[\s,]*)?(?:pamoq\b[\s,]*)?"
    r"(?:(?:(?:can|could|would|will)\s+you\s+|please\s+|kindly\s+|just\s+|now\s+|"
    r"i\s+(?:want|need|would like|'d like)\s+(?:you\s+)?to\s+|let'?s\s+|go ahead and\s+)+)?", re.IGNORECASE)
TYPE_WORD = r"(?:pie|donut|doughnut|bar|column|line|area|single[- ]number|number|kpi|table)"
CHART_NOUN = r"(?:chart|graph|plot|visual|visuali[sz]ation|diagram|card|tile|kpi|table)"
# Asking for a new chart: "add a pie chart of…", "create a graph showing…", "I want a chart of…"
NEW_CHART = re.compile(
    rf"^(add|create|build|make|draw|generate|put|place|include|pin|give me|show me|get me|"
    rf"i (?:want|need|would like|'d like))\s+(?:me\s+)?(?:a|an|another|one more|some|new)?\s*(?:new\s+)?"
    rf"(?:{TYPE_WORD}\s+)?{CHART_NOUN}s?\b\s*(?:of|showing|that shows|to show|for|with|about|on|comparing|"
    rf"breaking down|by|per)?\s*(.*)$", re.IGNORECASE)
# "plot orders over time", "graph sales by branch", "visualise orders per status"
PLOT = re.compile(r"^(plot|graph|chart|visuali[sz]e|draw)\s+(?!(?:a|an|the)\s+(?:chart|graph))(.+)$", re.IGNORECASE)
ADD_VERBS = {"add", "put", "place", "include", "pin"}
# Changes to charts that are already there. Matched at the start, after any polite opening.
EDIT = re.compile(
    r"^(remove|delete|drop|hide|unhide|unpin|get rid of|take (?:off|out|away|down)|bring back|restore|"
    r"move|resize|rename|retitle|reorder|replace|swap|switch|convert|turn|enlarge|shrink|expand|widen|"
    r"show (?:the |all |me the )?hidden|show all (?:the )?(?:charts|cards))\b|"
    r"^make (?!(?:a|an|another|me|some)\b).+\b(bigger|smaller|wider|narrower|larger|full[- ]width|"
    r"(?:a|an|into an?)\s+(?:\w+\s+)?(?:chart|graph|table|number))\b|"
    r"^change (?!in\b|of\b|over\b|between\b)(?:the |my )?.+\b(to|into)\b", re.IGNORECASE)
AND_EDIT = re.compile(r"\b(and|then|also)\s+(remove|delete|hide|move|rename|replace|make the|change the)\b", re.IGNORECASE)


@dataclass
class Route:
    """What a request to the ask box is: a question to answer (maybe as a chosen chart, maybe pinned to
    the dashboard straight away), or a change to charts already on the dashboard."""
    kind: Literal["ask", "change"]
    question: str
    chart: ChartKind | None = None
    pin: bool = False


def requested_chart(text: str) -> ChartKind | None:
    m = REQUESTED_CHART.search(text)
    if not m:
        return None
    word = (m.group(1) or m.group(2) or "").lower()
    return "bar" if word == "column" else CHART_WORDS.get(word)


def wants_pin(text: str) -> bool:
    return bool(PIN.search(text))


def is_command(text: str) -> bool:
    return route(text).kind == "change"


def strip_polite(text: str) -> str:
    return text[POLITE.match(text).end():].strip()


def route(text: str) -> Route:
    body = strip_polite(text.strip())
    if EDIT.search(body):
        return Route("change", text)
    m = NEW_CHART.match(body)
    if m:
        verb, rest = m.group(1).lower(), m.group(2)
        if AND_EDIT.search(rest):                 # "add a chart of X and remove Y"
            return Route("change", text)
        question = _clean_question(rest) or text
        return Route("ask", question, requested_chart(body) or _type_word(body), verb in ADD_VERBS or wants_pin(text))
    m = PLOT.match(body)
    if m:
        return Route("ask", _clean_question(m.group(2)) or text, requested_chart(body), wants_pin(text))
    return Route("ask", text, requested_chart(text), wants_pin(text))


def _type_word(text: str) -> ChartKind | None:
    m = re.search(rf"\b({TYPE_WORD})\s+{CHART_NOUN}", text, re.IGNORECASE)
    if not m:
        return None
    w = m.group(1).lower().replace("-", " ")
    return {"column": "bar", "donut": "pie", "doughnut": "pie", "area": "line", "kpi": "number",
            "single number": "number"}.get(w, CHART_WORDS.get(w))


def _clean_question(rest: str) -> str:
    """The data part of "add a chart of <X> as a pie to the dashboard at the top"."""
    q = REQUESTED_CHART.sub("", rest)
    q = re.sub(r"\b(?:and\s+)?(?:add|pin|put|save)\s+(?:it|this|that)\b.*$|\bpin (?:it|this|that)\b", "", q, flags=re.IGNORECASE)
    q = re.sub(r"\b(?:to|on|onto|in|into)\s+(?:my|the|our)\s+(?:dashboard|board)\b|\bat the (?:top|bottom)\b", "", q, flags=re.IGNORECASE)
    q = q.strip(" .,!?")
    return q if len(q) >= 3 else ""


class Action(BaseModel):
    type: Literal["add", "remove", "show", "change", "move", "rename"]
    card: str | None = Field(default=None, description="Number of an existing card from the list (e.g. \"3\"). Not for add.")
    question: str | None = Field(default=None, description="For add: the data question the new chart answers, in plain words")
    chart: ChartKind | None = Field(default=None, description="For add/change: the chart type asked for, if any")
    width: Literal["quarter", "half", "full"] | None = Field(default=None, description="For change: small, medium or large")
    position: Literal["top", "bottom"] | None = Field(default=None, description="For move (or add): where to put it")
    title: str | None = Field(default=None, max_length=80, description="For rename: the new title, in the user's words")


class Plan(BaseModel):
    actions: list[Action] = Field(default_factory=list, max_length=8)
    reply: str = Field(description="One short sentence telling the user what will change, or why nothing can")


INSTRUCTIONS = """\
You edit a business dashboard on request. You get the dashboard's cards (id, title, chart type,
hidden or not) and the user's request. Return the actions that do exactly what they asked:
- add: a new chart. Put the data question it should answer in `question` (e.g. "number of orders per
  status"), and `chart` if they named a type. Use add only when they ask for a new chart.
- remove: take a card off the dashboard (it can be shown again later).
- show: bring back a hidden card.
- change: change a card's chart type (`chart`) or size (`width`: quarter = small, half = medium,
  full = large).
- move: move a card to the `position` top or bottom.
- rename: give a card a new `title` (use the user's exact words for it).
Refer to existing cards ONLY by their number from the list. Match the user's words to card titles; if a
request matches several cards (e.g. "remove the units charts"), return one action per card. If nothing
matches, return no actions and say so in `reply`. Never invent numbers."""


async def plan(settings: Settings, cards: list[dict], text: str) -> Plan:
    from pydantic_ai import Agent

    listing = "\n".join(f"{i + 1}. {c['title']} ({c['chart']}{', hidden' if c.get('hidden') else ''})"
                         + (f" - asked as “{c['question']}”" if c.get("question") else "")
                         for i, c in enumerate(cards)) or "(no cards)"
    try:
        agent = Agent(ask.make_model(settings), output_type=ask.output_spec(settings, Plan),
                      instructions=INSTRUCTIONS, retries=1)
        out = (await agent.run(f"Cards:\n{listing}\n\nRequest: {text}")).output
    except Exception:  # noqa: BLE001 - the rules below still understand most requests
        out = Plan(actions=[], reply="")
    valid = []
    for a in out.actions:
        if a.type == "add":
            if a.question and a.question.strip():
                valid.append(a)
            continue
        ref = (a.card or "").strip().lstrip("#")
        m = re.match(r"(\d+)\b", ref)
        if m:
            ref = m.group(1)
        if ref.isdigit() and 1 <= int(ref) <= len(cards):
            a.card = cards[int(ref) - 1]["id"]
        elif ref not in {c["id"] for c in cards}:
            continue                         # anything pointing at a card that doesn't exist is dropped
        if a.type == "change" and not a.chart and not a.width:
            continue
        if a.type == "rename" and not (a.title or "").strip():
            continue
        valid.append(a)
    # Changes to existing cards: a rule reading that finds its card is checkable and wins; the model
    # covers new charts and wording the rules can't place
    # "add a chart of X and remove Y": each part read on its own
    parts = clauses(text)
    rules = [a for part in parts if not ADD.search(part) for a in rule_plan(cards, part)]
    rule_adds = [a for part in parts for a in rule_add(part)]
    adds = rule_adds or [a for a in valid if a.type == "add"]
    out.actions = (rules + adds) if rules else ([a for a in valid if a.type != "add"] + adds)
    if not out.actions and not out.reply:
        out.reply = "pamoq couldn't tell which chart you mean. Use its title, e.g. “remove Sales by branch”."
    return out


VERBS = [("remove", re.compile(r"\b(remove|delete|drop|hide|unpin|get rid of|take (off|out))\b", re.IGNORECASE)),
         ("show", re.compile(r"\b(show|unhide|bring back|restore)\b", re.IGNORECASE)),
         ("move", re.compile(r"\b(move|put)\b.*\b(top|first|bottom|last|end|start)\b", re.IGNORECASE)),
         ("change", re.compile(r"\b(make|change|switch|turn|convert|resize|replace|swap|enlarge|shrink|expand|widen)\b", re.IGNORECASE))]
RENAME = re.compile(r"\b(?:rename|retitle)\s+(?:the\s+)?(.+?)\s+(?:chart\s+|graph\s+|card\s+)?(?:to|as)\s+[\"“']?(.+?)[\"”']?\s*[.!]?$",
                    re.IGNORECASE)
STOP = {"the", "a", "an", "chart", "charts", "graph", "card", "tile", "plot", "of", "to", "by", "on", "my", "it",
        "this", "that", "please", "into", "as", "make", "change", "remove", "delete", "hide", "show", "move", "top",
        "bottom", "bar", "line", "pie", "table", "number", "bigger", "smaller", "wider", "large", "small", "medium",
        "dashboard", "from", "put", "first", "last", "and", "over", "time", "back", "bring", "get", "rid", "drop"}


def _stem(w: str) -> str:
    return w[:-1] if w.endswith("s") and len(w) > 3 else w


ADD = re.compile(r"\b(?:add|create|put|include|build)\s+(?:a|an|another|one more|new)?\s*(?:new\s+)?"
                 r"(?:chart|graph|card|tile|plot|kpi|visual)\s+(?:of|showing|for|with|about|on|that shows)\s+(.+)", re.IGNORECASE)


# Words people use interchangeably for the same thing on a chart
SAME = {"revenue": "money", "sale": "money", "amount": "money", "taking": "money", "turnover": "money",
        "income": "money", "earning": "money", "value": "money", "transaction": "order", "record": "order",
        "row": "order", "purchase": "order", "store": "branch", "shop": "branch", "outlet": "branch",
        "item": "product", "sku": "product", "method": "payment", "paid": "payment"}


def _words(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z]+", text.lower()):
        w = _stem(w)
        out.add(SAME.get(w, w))
    return out


STOP_WORDS = _words(" ".join(STOP)) | {"per", "for", "with", "is", "are", "what", "how", "many", "much"}


def _score(card: dict, words: set[str], over_time: bool) -> float:
    """How well a request's words name a card: title words count fully, and the question a pinned chart
    was made from breaks ties (the person may use the words they asked with, not pamoq's title)."""
    title = _words(card["title"])
    asked = _words(card.get("question") or "") - title
    return (len(words & title) + 0.5 * len(words & asked)
            + (0.5 if over_time and "time" in card["title"].lower() else 0))


def _best_cards(cards: list[dict], words_text: str, plural: bool, verb: str = "") -> list[dict]:
    words = _words(words_text) - STOP_WORDS
    over_time = bool(re.search(r"\bover time\b|\btrend\b", words_text, re.IGNORECASE))
    scored = []
    for i, c in enumerate(cards):
        score = _score(c, words, over_time)
        if verb == "show" and not c.get("hidden"):
            score -= 0.25
        if score > 0:
            scored.append((score, i, c))
    if not scored:
        return []
    best = max(s for s, _, _ in scored)
    top = [c for s, _, c in scored if s == best]
    # A tie on one card: the most recent of them (the chart someone just added is the likely one)
    return top if plural else [max((x for x in scored if x[0] == best), key=lambda x: x[1])[2]]


CLAUSE = re.compile(r"\s*(?:,\s*)?\b(?:and then|and also|then|also|and|plus)\b\s*(?=(?:please\s+)?(?:add|remove|delete|drop|hide|"
                    r"unhide|move|rename|replace|swap|make|change|show|bring|put|create|switch|turn|get rid|take)\b)",
                    re.IGNORECASE)


def clauses(text: str) -> list[str]:
    """Splits a request with several changes into one request per change."""
    return [p.strip(" ,.") for p in CLAUSE.split(text) if p and p.strip(" ,.")]


def rule_add(text: str) -> list[Action]:
    """ "Add a chart of total sales per category as a pie chart" → add: "total sales per category" (pie)."""
    m = ADD.search(text)
    if not m:
        return []
    question = REQUESTED_CHART.sub("", m.group(1))
    question = re.sub(r"\b(to|on|in)\s+(the\s+)?dashboard\b|\bat the (top|bottom)\b", "", question, flags=re.IGNORECASE)
    question = question.strip(" .,!?")
    if len(question) < 3:
        return []
    position = "top" if re.search(r"\bat the top\b|\bfirst\b", text, re.IGNORECASE) else None
    return [Action(type="add", question=question, chart=requested_chart(text), position=position)]


def rule_plan(cards: list[dict], text: str) -> list[Action]:
    """The request read by rules: the verb, the chart type or position, and the cards whose titles best
    match the remaining words. Used when the model returns nothing usable."""
    if ADD.search(text):
        return []
    rn = RENAME.search(text)
    if rn:
        target = _best_cards(cards, rn.group(1), plural=False)
        return [Action(type="rename", card=target[0]["id"], title=rn.group(2).strip()[:80])] if target else []
    verb = next((v for v, rx in VERBS if rx.search(text)), None)
    if not verb:
        return []
    if verb == "show" and re.search(r"\b(hidden|all)\b", text, re.IGNORECASE) and not (_words(text) - STOP_WORDS - {"hidden", "all"}):
        return [Action(type="show", card=c["id"]) for c in cards if c.get("hidden")]   # "show the hidden charts"
    plural = bool(re.search(r"\b(charts|graphs|cards|all)\b", text, re.IGNORECASE))
    targets = _best_cards(cards, text, plural, verb)
    if not targets:
        return []
    chart = requested_chart(text) or next((CHART_WORDS[w] for w in ("pie", "bar", "line", "table") if re.search(rf"\b{w}\b", text, re.IGNORECASE)), None)
    width = ("full" if re.search(r"\b(bigger|larger|large|wider|full|enlarge|expand|widen)\b", text, re.IGNORECASE) else
             "quarter" if re.search(r"\b(smaller|small|narrower|shrink)\b", text, re.IGNORECASE) else
             "half" if re.search(r"\bmedium\b", text, re.IGNORECASE) else None)
    position = ("top" if re.search(r"\b(top|first|start)\b", text, re.IGNORECASE) else
                "bottom" if re.search(r"\b(bottom|last|end)\b", text, re.IGNORECASE) else None)
    out = []
    for c in targets:
        if verb == "change" and (chart or width):
            out.append(Action(type="change", card=c["id"], chart=chart, width=width))
        elif verb == "move" and position:
            out.append(Action(type="move", card=c["id"], position=position))
        elif verb in ("remove", "show"):
            out.append(Action(type=verb, card=c["id"]))
    return out


def apply_to_layout(layout: dict | None, cards: list[dict], actions: list[Action]) -> tuple[dict, list[str]]:
    """Applies remove/show/change/move to a layout. Returns the new layout and what was done, in words."""
    layout = {"order": list((layout or {}).get("order") or [c["id"] for c in cards]),
              "cards": dict((layout or {}).get("cards") or {})}
    titles = {c["id"]: c["title"] for c in cards}
    for c in cards:
        if c["id"] not in layout["order"]:
            layout["order"].append(c["id"])
    done = []
    for a in actions:
        if a.type == "add" or a.card not in titles:
            continue
        o = dict(layout["cards"].get(a.card) or {})
        t = titles[a.card]
        if a.type == "remove":
            o["hidden"] = True
            done.append(f"Removed “{t}”")
        elif a.type == "show":
            o["hidden"] = False
            done.append(f"Brought back “{t}”")
        elif a.type == "change":
            if a.chart:
                o["chart"] = a.chart
                done.append(f"Changed “{t}” to a {'share' if a.chart == 'pie' else a.chart} chart")
            if a.width:
                o["width"] = a.width
                done.append(f"Made “{t}” {SIZE_WORDS[a.width]}")
        elif a.type == "rename" and a.title:
            o["title"] = a.title.strip()[:80]
            done.append(f"Renamed “{t}” to “{o['title']}”")
        elif a.type == "move" and a.position:
            layout["order"].remove(a.card)
            if a.position == "top":
                layout["order"].insert(0, a.card)
            else:
                layout["order"].append(a.card)
            done.append(f"Moved “{t}” to the {a.position}")
        layout["cards"][a.card] = o
    return layout, done
