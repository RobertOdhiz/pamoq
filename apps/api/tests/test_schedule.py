import datetime as dt

import pytest
from pydantic import ValidationError

from pamoq.schedule import Interval, Manual, Times, describe, next_run, parse

UTC = dt.UTC


def at(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s).replace(tzinfo=UTC)


def test_manual_never_runs():
    assert next_run(Manual(), "UTC", at("2026-11-14T10:00")) is None


def test_interval_counts_from_last_sync():
    s = Interval(hours=6)
    assert next_run(s, "UTC", at("2026-11-14T10:00"), last_sync=at("2026-11-14T09:00")) == at("2026-11-14T15:00")
    # overdue (e.g. after downtime) → run straight away rather than waiting another 6 hours
    assert next_run(s, "UTC", at("2026-11-14T22:00"), last_sync=at("2026-11-14T09:00")) == at("2026-11-14T22:01")


def test_times_in_workspace_timezone():
    s = Times(times=["08:00", "17:30"])
    # Nairobi is UTC+3: 08:00 local = 05:00 UTC, 17:30 local = 14:30 UTC
    assert next_run(s, "Africa/Nairobi", at("2026-11-14T04:00")) == at("2026-11-14T05:00")
    assert next_run(s, "Africa/Nairobi", at("2026-11-14T05:00")) == at("2026-11-14T14:30")
    assert next_run(s, "Africa/Nairobi", at("2026-11-14T15:00")) == at("2026-11-15T05:00")


def test_weekdays_only_skips_weekend():
    s = Times(times=["09:00"], days=[0, 1, 2, 3, 4])
    # 2026-11-13 is a Friday; after Friday 09:00 the next run is Monday 16th
    assert next_run(s, "UTC", at("2026-11-13T10:00")) == at("2026-11-16T09:00")


def test_local_time_holds_across_daylight_saving():
    s = Times(times=["08:00"])
    # London: 08:00 is 07:00 UTC in summer, 08:00 UTC in winter (clocks went back 2026-10-25)
    assert next_run(s, "Europe/London", at("2026-10-20T12:00")) == at("2026-10-21T07:00")
    assert next_run(s, "Europe/London", at("2026-10-26T12:00")) == at("2026-10-27T08:00")


def test_times_are_validated_sorted_and_deduplicated():
    assert Times(times=["17:30", "8:00", "08:00"]).times == ["08:00", "17:30"]
    with pytest.raises(ValidationError):
        Times(times=["25:00"])
    with pytest.raises(ValidationError):
        Times(times=[])
    with pytest.raises(ValidationError):
        Interval(hours=5)


def test_parse_and_describe():
    assert describe(parse(None)) == "Every 6 hours"
    assert describe(parse({"type": "manual"})) == "Only when you click Sync now"
    assert describe(parse({"type": "times", "times": ["08:00"], "days": [0, 1, 2, 3, 4]})) == \
        "Once a day at 08:00, weekdays"
    assert describe(Times(times=["08:00", "13:00", "18:00"], days=[0, 2, 4])) == \
        "3 times a day at 08:00, 13:00, 18:00, Mon Wed Fri"


def test_transient_errors_detected_through_dlt_wrapping():
    import requests

    from pamoq.sync import is_transient

    try:
        try:
            raise requests.exceptions.ChunkedEncodingError("Connection broken: IncompleteRead")
        except Exception as inner:
            raise RuntimeError("PipelineStepFailed") from inner
    except RuntimeError as wrapped:
        assert is_transient(wrapped)
    assert not is_transient(ValueError("bad data"))
