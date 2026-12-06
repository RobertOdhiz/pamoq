"""Summarize opted-in onboarding events from pamoq web logs."""

import json
import statistics
import sys
from collections import Counter

counts = Counter()
timings = {"demo_answer": [], "workspace_answer": []}
demo_conversions = 0

for line in sys.stdin:
    _, marker, payload = line.partition("pamoq.onboarding ")
    if not marker:
        continue
    try:
        row = json.loads(payload)
        event = row["event"]
        seconds = int(row["seconds"])
        after_demo = row["afterDemo"] is True
    except (ValueError, KeyError, TypeError):
        continue
    counts[event] += 1
    if event in timings:
        timings[event].append(seconds)
    if event == "data_added" and after_demo:
        demo_conversions += 1


def rate(numerator: int, denominator: int) -> str:
    return f"{numerator / denominator:.1%}" if denominator else "—"


def median(values: list[int]) -> str:
    return f"{statistics.median(values):g}s" if values else "—"


print(f"Measured onboarding visits: {counts['visit']}")
print(f"Demo opens: {counts['demo_opened']}")
print(f"Demo answers revealed: {counts['demo_answer']} ({rate(counts['demo_answer'], counts['demo_opened'])} of demo opens)")
print(f"First workspace answers: {counts['workspace_answer']} ({rate(counts['workspace_answer'], counts['visit'])} of measured visits)")
print(f"Median time to demo answer: {median(timings['demo_answer'])}")
print(f"Median time to workspace answer: {median(timings['workspace_answer'])}")
print(f"Demo visitors who added their own data: {demo_conversions} ({rate(demo_conversions, counts['demo_opened'])} of demo opens)")
print(f"Visits with a pinned answer: {counts['answer_pinned']}")
