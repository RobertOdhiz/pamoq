"""Sync schedules users control: every N hours, at set times on chosen days, or manual only.

Times are wall-clock times in the workspace time zone, so "08:00" stays 08:00 across daylight-saving
changes. The scheduler only needs next_run(): connections store the result as next_sync_at.
"""

import datetime as dt
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from pydantic import BaseModel, Field, TypeAdapter, field_validator

INTERVAL_HOURS = (1, 2, 3, 4, 6, 8, 12, 24)
INTERVAL_MINUTES = (5, 15, 30)       # only for database replicas (see routes/connections)
MAX_TIMES_PER_DAY = 24
DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class Manual(BaseModel):
    type: Literal["manual"] = "manual"


class Interval(BaseModel):
    type: Literal["interval"] = "interval"
    hours: int = 6
    minutes: int | None = None       # when set, every N minutes instead of hours

    @field_validator("minutes")
    @classmethod
    def allowed_minutes(cls, v: int | None) -> int | None:
        if v is not None and v not in INTERVAL_MINUTES:
            raise ValueError(f"Choose one of {', '.join(map(str, INTERVAL_MINUTES))} minutes")
        return v

    @property
    def step(self) -> dt.timedelta:
        return dt.timedelta(minutes=self.minutes) if self.minutes else dt.timedelta(hours=self.hours)

    @field_validator("hours")
    @classmethod
    def allowed(cls, v: int) -> int:
        if v not in INTERVAL_HOURS:
            raise ValueError(f"Choose one of {', '.join(map(str, INTERVAL_HOURS))} hours")
        return v


class Times(BaseModel):
    type: Literal["times"] = "times"
    times: list[str] = Field(min_length=1, max_length=MAX_TIMES_PER_DAY)  # "HH:MM", 24h
    days: list[int] = Field(default_factory=lambda: list(range(7)), min_length=1)  # 0 = Monday

    @field_validator("times")
    @classmethod
    def valid_times(cls, v: list[str]) -> list[str]:
        out = set()
        for t in v:
            try:
                h, m = t.split(":")
                parsed = dt.time(int(h), int(m))
            except ValueError:
                raise ValueError(f"“{t}” isn't a valid time (use HH:MM)") from None
            out.add(parsed.strftime("%H:%M"))
        return sorted(out)

    @field_validator("days")
    @classmethod
    def valid_days(cls, v: list[int]) -> list[int]:
        if any(d not in range(7) for d in v):
            raise ValueError("Days must be 0 (Monday) to 6 (Sunday)")
        return sorted(set(v))


Schedule = Annotated[Manual | Interval | Times, Field(discriminator="type")]
schedule_adapter: TypeAdapter[Manual | Interval | Times] = TypeAdapter(Schedule)
DEFAULT = Interval(hours=6)


def parse(raw: dict | None) -> Manual | Interval | Times:
    return schedule_adapter.validate_python(raw) if raw else DEFAULT


def valid_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"Unknown time zone “{name}”") from None
    return name


def timezones() -> list[str]:
    return sorted(z for z in available_timezones() if "/" in z and not z.startswith(("Etc/", "SystemV/")))


def next_run(schedule: Manual | Interval | Times, tz: str, after: dt.datetime,
             last_sync: dt.datetime | None = None) -> dt.datetime | None:
    """Next time a sync is due, strictly after `after` (UTC-aware). None for manual."""
    if isinstance(schedule, Manual):
        return None
    if isinstance(schedule, Interval):
        base = last_sync or after
        nxt = base + schedule.step
        return nxt if nxt > after else after + dt.timedelta(minutes=1)
    zone = ZoneInfo(tz)
    local_after = after.astimezone(zone)
    times = [dt.time.fromisoformat(t) for t in schedule.times]
    for offset in range(8):
        day = local_after.date() + dt.timedelta(days=offset)
        if day.weekday() not in schedule.days:
            continue
        for t in times:
            candidate = dt.datetime.combine(day, t, tzinfo=zone)
            # Normalise times that don't exist (spring-forward gap) via a UTC round trip
            candidate = candidate.astimezone(dt.UTC)
            if candidate > after:
                return candidate
    return None  # unreachable with at least one day selected


def describe(schedule: Manual | Interval | Times) -> str:
    if isinstance(schedule, Manual):
        return "Only when you click Sync now"
    if isinstance(schedule, Interval):
        if schedule.minutes:
            return f"Every {schedule.minutes} minutes"
        return "Every hour" if schedule.hours == 1 else f"Every {schedule.hours} hours"
    n = len(schedule.times)
    when = "Once a day" if n == 1 else f"{n} times a day"
    days = schedule.days
    if days == list(range(7)):
        on = ""
    elif days == list(range(5)):
        on = ", weekdays"
    elif days == [5, 6]:
        on = ", weekends"
    else:
        on = ", " + " ".join(DAY_NAMES[d] for d in days)
    return f"{when} at {', '.join(schedule.times)}{on}"
