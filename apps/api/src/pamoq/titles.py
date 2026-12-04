"""Chart titles and "what this shows" lines, written by the model from facts pamoq computed.

Code decides what a chart computes (measure, aggregation, grouping, time grain); the model only names
it. Every title is checked before it's used, and pamoq's own wording stays when a check fails:
  - no numbers in titles: dashboards refresh, so "KES 43m in sales" would soon be wrong
  - a chart that counts rows can't promise money, and a total can't claim to be a count
  - short enough to read at a glance
"""

import asyncio
import logging
import re

from pydantic import BaseModel, Field

from pamoq import ask
from pamoq.config import Settings

log = logging.getLogger(__name__)
NAMING_TIMEOUT_S = 40

MAX_TITLE = 60
MAX_SUBTITLE = 110
MONEY_WORDS = re.compile(r"\b(sales?|revenue|amounts?|income|turnover|earnings|spend(ing)?|value|kes|usd|ksh)\b", re.IGNORECASE)
COUNT_WORDS = re.compile(r"\b(count|number of|how many|records|rows|entries|orders|transactions)\b", re.IGNORECASE)
DIGITS = re.compile(r"\d")
YEARS = re.compile(r"\b(19|20)\d{2}\b")
MEASURE_WORDS = re.compile(r"\b(quantit\w*|units?|amounts?|sum|average|avg|value|revenue|sales?|sell\w*|sold|price|weight|kes|usd)\b", re.IGNORECASE)
VAGUE_PERIOD = re.compile(r"\b(period|over (the |a |one |\d+ )?(year|quarter|month|week|day)s?|(one|single)[- ](year|month|week|day))\b", re.IGNORECASE)
PERIOD = re.compile(r"\b(this|last|the|per|each|for the)\s+(year|quarter|month|week|day)\b|\b(annual|yearly|ytd)\b", re.IGNORECASE)


class Named(BaseModel):
    index: int
    title: str = Field(description="Short, specific chart title in plain words, no numbers")
    subtitle: str = Field(description="One short line saying exactly what is shown, e.g. 'Total sales (KES) per branch, top 12'")


class Names(BaseModel):
    charts: list[Named]


INSTRUCTIONS = """\
You name charts on a business dashboard for non-technical readers. For each numbered chart you get
exactly what it computes. Write:
- title: short and specific (at most 7 words), in the language of the business (e.g. "Sales by branch",
  "Orders over time", "Which products sell most"). Use the given display names. NO numbers or values:
  the data refreshes. Don't call a count of rows "sales" or "revenue"; call it orders, records, or
  whatever one row is (see the dataset description).
- subtitle: one plain line saying what is measured, how (total, average, number of rows), grouped by
  what, and any limit (e.g. "top 12, the rest grouped as Other"; "per month").
Only say "top N" when the facts say the rest is grouped as Other. Never mention a time period
(this year, monthly, per day) unless the facts give one. Keep the index numbers. Don't invent
anything that isn't in the facts."""


def describe(facts: dict) -> str:
    agg = {"sum": "total", "avg": "average", "count": "number of rows", "count_distinct": "number of different"}
    what = agg.get(facts.get("agg", ""), facts.get("agg", ""))
    if facts.get("measure") and facts.get("agg") != "count":
        what += f" {facts['measure']}"
    parts = [f"chart={facts.get('chart')}", f"value={what}"]
    if facts.get("dimension"):
        parts.append(f"grouped by {facts['dimension']}" + (f" per {facts['grain']}" if facts.get("grain") else ""))
    if facts.get("top") and facts.get("other"):    # only when something was actually cut
        parts.append(f"top {facts['top']}, the rest as Other")
    if facts.get("note"):
        parts.append(facts["note"])
    return "; ".join(parts)


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2}


def _stem(w: str) -> str:
    return w[:-3] + "y" if w.endswith("ies") else w[:-1] if w.endswith("s") and not w.endswith("ss") else w


def _vocab(text: str | None) -> set[str]:
    return {_stem(w) for w in _words(re.sub(r"\(.*?\)", "", text or ""))} - {"total", "number", "name", "date", "the"}


def matches_chart(text: str, facts: dict, others: list[dict]) -> bool:
    """The text talks about this chart, not a neighbour: it names this chart's grouping (bars) and no
    grouping or measure that only another chart in the batch has. Catches small models shifting
    names by one chart."""
    words = {_stem(w) for w in _words(text)}
    own = _vocab(facts.get("dimension")) | _vocab(facts.get("measure"))
    dim = _vocab(facts.get("dimension"))
    if facts.get("chart") == "bar" and dim and facts.get("dimension") != "dataset" and not (words & dim):
        return False
    foreign = set()
    for o in others:
        foreign |= (_vocab(o.get("dimension")) | _vocab(o.get("measure"))) - own
    return not (words & foreign)


def _unless_redundant(title: str, subtitle: str) -> str:
    """No subtitle that only repeats the title ("Total Order Amount" / "total order amount")."""
    filler = {"total", "number", "row", "record", "of", "the", "all", "sum", "count", "per", "dataset", "in"}
    extra = {_stem(w) for w in _words(subtitle)} - {_stem(w) for w in _words(title)} - filler
    return subtitle if extra else ""


def subtitle_ok(subtitle: str, facts: dict) -> bool:
    subtitle = subtitle.strip()
    if not subtitle or len(subtitle) > MAX_SUBTITLE or VAGUE_PERIOD.search(subtitle):
        return False                       # "over the one-month period": invented by small models
    if PERIOD.search(subtitle) and not facts.get("grain"):
        return False
    return not (facts.get("agg") == "count" and MEASURE_WORDS.search(subtitle) and
                not re.search(r"\b(number|count)\b", subtitle, re.IGNORECASE))


def acceptable(title: str, subtitle: str, facts: dict) -> bool:
    """Is the title true to what the chart computes? (subtitle checked separately, see subtitle_ok)"""
    title = title.strip()
    if not title or len(title) > MAX_TITLE:
        return False
    agg, measure = facts.get("agg"), facts.get("measure") or ""
    if agg == "count" and MEASURE_WORDS.search(title):
        return False                       # "Quantities sold" over a row count
    if agg in ("sum", "avg") and measure and not (
            _words(title) & _words(re.sub(r"\(.*?\)", "", measure))
            or (MONEY_WORDS.search(measure) and (MONEY_WORDS.search(title) or re.search(r"\bsell", title, re.IGNORECASE)))):
        return False                       # a total must say what it totals
    fixed = YEARS.sub("", title)
    if re.search(r"\b(top|first)\s+\d+", title, re.IGNORECASE) and not facts.get("other"):
        return False                       # "Top 12 branches" when there are only 6: say "by branch"
    if PERIOD.search(title) and not facts.get("grain"):
        return False                       # "for the year" when the chart covers all the data
    if facts.get("top"):
        fixed = re.sub(rf"\b(top|first)\s+{facts['top']}\b", "", fixed, flags=re.IGNORECASE)   # a fixed limit, not data
    if DIGITS.search(fixed) or ("{" in title):
        return False                       # numbers go stale; a year in a fixed comparison is fine
    counts = facts.get("agg") == "count"
    if counts and MONEY_WORDS.search(title) and not (facts.get("measure") and MONEY_WORDS.search(facts["measure"])):
        return False                       # "Total sales" over a row count: the bug this guards against
    return not (facts.get("agg") in ("sum", "avg") and re.search(r"\b(count|number of|how many)\b", title, re.IGNORECASE))


def rule_title(facts: dict) -> str:
    """pamoq's own wording, from the facts alone (used when the model's title fails the checks)."""
    m, d = facts.get("measure"), facts.get("dimension")
    what = {"sum": f"Total {m}", "avg": f"Average {m}", "count_distinct": f"Different {m}"}.get(
        facts.get("agg", ""), "Records") if m or facts.get("agg") == "count" else "Records"
    if facts.get("agg") == "count":
        what = "Records"
    if facts.get("chart") == "line":
        return f"{what} over time" + (f" ({d})" if d and d.lower() not in ("date", "month") else "")
    if d and d != "dataset":
        return f"{what} by {d}"
    return "Number of records" if what == "Records" else what


def rule_subtitle(facts: dict) -> str:
    """A plain sentence: "Total Sales (KES) per branch, top 12 (the rest grouped as Other)"."""
    m, d = facts.get("measure"), facts.get("dimension")
    what = {"sum": f"Total {m}", "avg": f"Average {m}", "count_distinct": f"Number of different {m}"}.get(
        facts.get("agg", ""), "Number of records")
    if facts.get("agg") == "count" or not m:
        what = "Number of records"
    if facts.get("grain"):
        what += f" per {facts['grain']}"
    if d and d.lower() not in ("date", "dataset") and not facts.get("grain"):
        what += f" per {d.lower()}"
    if facts.get("top") and facts.get("other"):
        what += f", top {facts['top']} (the rest grouped as Other)"
    return what


async def name_charts(settings: Settings, items: list[dict], context: str = "",
                      use_ai: bool = True) -> list[tuple[str, str] | None]:
    """items: [{"title": current, "facts": {...}}]. Returns (title, subtitle) per item, or None to keep
    the current title. Never raises: titles are a nicety, not a reason to fail an import."""
    out: list[tuple[str, str] | None] = [None] * len(items)
    numbered = [(i, it) for i, it in enumerate(items) if it.get("facts")]
    for i, it in numbered:
        keep = it["title"] if acceptable(it["title"], "", it["facts"]) else rule_title(it["facts"])
        out[i] = (keep, _unless_redundant(keep, rule_subtitle(it["facts"])))
    if not numbered or not use_ai:
        return out
    prompt = (f"About the data: {context}\n\n" if context else "") + "\n".join(
        f"{i}. {describe(it['facts'])}" for i, it in numbered)
    try:
        from pydantic_ai import Agent
        agent = Agent(ask.make_model(settings), output_type=ask.output_spec(settings, Names),
                      instructions=INSTRUCTIONS, retries=1)
        # A slow or stuck model mustn't hold up the dashboard: the rule titles above are fine
        named = (await asyncio.wait_for(agent.run(prompt), timeout=NAMING_TIMEOUT_S)).output
    except Exception as e:  # noqa: BLE001
        log.info("chart naming unavailable: %s", e.__class__.__name__)
        return out
    for n in named.charts:
        if 0 <= n.index < len(items) and items[n.index].get("facts"):
            facts = items[n.index]["facts"]
            others = [it["facts"] for j, it in numbered if j != n.index]
            subtitle = n.subtitle.strip().rstrip(".")
            title = (n.title.strip().rstrip(".")
                     if acceptable(n.title, "", facts) and matches_chart(n.title, facts, others) else out[n.index][0])
            sub = subtitle if subtitle_ok(subtitle, facts) and matches_chart(subtitle, facts, others) else rule_subtitle(facts)
            out[n.index] = (title, _unless_redundant(title, sub[:1].upper() + sub[1:]))
    return out
