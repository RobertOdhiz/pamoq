"use client";

import { X } from "lucide-react";
import { useId, useState } from "react";
import type { Schedule } from "@/lib/api";

const INTERVALS = [1, 2, 3, 4, 6, 8, 12, 24];
const MINUTES = [5, 15, 30];   // database replicas only: they read just what changed
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MAX_TIMES = 24;

export function describeSchedule(s: Schedule): string {
  if (s.type === "manual") return "Only when you click Sync now";
  if (s.type === "interval") return s.minutes ? `Every ${s.minutes} minutes` : s.hours === 1 ? "Every hour" : `Every ${s.hours} hours`;
  const n = s.times.length;
  const when = n === 1 ? "Once a day" : `${n} times a day`;
  const d = [...s.days].sort();
  const on = d.length === 7 ? "" : d.join() === "0,1,2,3,4" ? ", weekdays" : d.join() === "5,6" ? ", weekends" : `, ${d.map((i) => DAYS[i]).join(" ")}`;
  return `${when} at ${[...s.times].sort().join(", ")}${on}`;
}

// Lets users pick how often and exactly when a connection syncs.
export function ScheduleEditor({ value, onChange, timezone, minutes = false }:
  { value: Schedule; onChange: (s: Schedule) => void; timezone?: string; minutes?: boolean }) {
  const [newTime, setNewTime] = useState("12:00");
  const group = useId(); // each editor needs its own radio group when several are on one page
  const times = value.type === "times" ? value : { type: "times" as const, times: ["08:00"], days: [0, 1, 2, 3, 4, 5, 6] };

  const option = (type: Schedule["type"], label: string, hint: string) => (
    <label className={`flex cursor-pointer gap-3 rounded-lg border p-3 transition ${value.type === type ? "border-accent bg-accent/5" : "border-line hover:border-accent/40"}`}>
      <input type="radio" name={group} className="mt-1 accent-[var(--accent)]" checked={value.type === type}
        onChange={() => onChange(type === "manual" ? { type: "manual" } : type === "interval" ? { type: "interval", hours: 6 } : times)} />
      <span className="flex flex-col">
        <span className="text-sm font-medium">{label}</span>
        <span className="text-xs text-muted">{hint}</span>
      </span>
    </label>
  );

  function addTime() {
    if (value.type !== "times" || value.times.includes(newTime) || value.times.length >= MAX_TIMES) return;
    onChange({ ...value, times: [...value.times, newTime].sort() });
  }

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-2 text-sm font-medium">How often should it sync?</legend>
      {option("interval", "Repeat automatically", "Sync every few hours, around the clock.")}
      {value.type === "interval" && (
        <div className="ml-9 flex items-center gap-2 text-sm">
          Every
          <select aria-label="Time between syncs" value={value.minutes && minutes ? `m${value.minutes}` : `h${value.hours}`}
            onChange={(e) => {
              const n = Number(e.target.value.slice(1));
              onChange(e.target.value.startsWith("m") ? { type: "interval", hours: 1, minutes: n } : { type: "interval", hours: n });
            }}
            className="rounded-lg border border-line bg-surface px-2 py-1.5">
            {minutes && MINUTES.map((m) => <option key={`m${m}`} value={`m${m}`}>{m} minutes</option>)}
            {INTERVALS.map((h) => <option key={h} value={`h${h}`}>{h === 1 ? "hour" : `${h} hours`}</option>)}
          </select>
          <span className="text-muted">({value.minutes && minutes ? Math.round(1440 / value.minutes) : Math.round(24 / value.hours)} time{!value.minutes && 24 / value.hours === 1 ? "" : "s"} a day)</span>
        </div>
      )}

      {option("times", "At set times", "Choose exactly when, e.g. before your morning meeting.")}
      {value.type === "times" && (
        <div className="ml-9 flex flex-col gap-3 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            {value.times.map((t) => (
              <span key={t} className="flex items-center gap-1 rounded-full border border-line bg-background py-1 pl-3 pr-1 tabular-nums">
                {t}
                <button type="button" aria-label={`Remove ${t}`} disabled={value.times.length === 1}
                  onClick={() => onChange({ ...value, times: value.times.filter((x) => x !== t) })}
                  className="flex h-5 w-5 items-center justify-center rounded-full text-muted hover:bg-line hover:text-foreground disabled:opacity-30">
                  <X className="h-3 w-3" aria-hidden />
                </button>
              </span>
            ))}
            <span className="flex items-center gap-1">
              <input type="time" aria-label="Add a sync time" value={newTime} step={300}
                onChange={(e) => setNewTime(e.target.value)}
                className="rounded-lg border border-line bg-surface px-2 py-1 tabular-nums" />
              <button type="button" onClick={addTime} disabled={value.times.length >= MAX_TIMES || value.times.includes(newTime)}
                className="rounded-lg border border-line px-2.5 py-1 hover:border-accent/60 disabled:opacity-40">
                Add time
              </button>
            </span>
          </div>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Days">
            {DAYS.map((d, i) => {
              const on = value.days.includes(i);
              return (
                <button key={d} type="button" aria-pressed={on}
                  disabled={on && value.days.length === 1}
                  onClick={() => onChange({ ...value, days: on ? value.days.filter((x) => x !== i) : [...value.days, i].sort() })}
                  className={`w-12 rounded-lg border py-1.5 text-xs font-medium transition ${on ? "border-accent bg-accent text-white" : "border-line text-muted hover:border-accent/40"}`}>
                  {d}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {option("manual", "Only when I click Sync now", "Nothing runs on its own.")}

      <p className="mt-1 text-xs text-muted">
        {describeSchedule(value)}{value.type === "times" && timezone ? ` (${timezone.replace(/_/g, " ")} time)` : ""}.
      </p>
    </fieldset>
  );
}
