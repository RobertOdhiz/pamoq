// Number and date formatting shared by answers and charts.

export function formatNumber(v: unknown, compact = false): string {
  if (typeof v !== "number" || !Number.isFinite(v)) return v == null ? "-" : String(v);
  const abs = Math.abs(v);
  if (compact && abs >= 10_000) {
    return new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(v);
  }
  const digits = Number.isInteger(v) ? 0 : abs >= 100 ? 0 : 2;
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: digits }).format(v);
}

// Dates arrive as ISO strings. Pick the coarsest format that still tells them apart.
export function dateFormatter(values: string[]): (v: string) => string {
  const dates = values.map((v) => new Date(v)).filter((d) => !Number.isNaN(d.getTime()));
  const allFirstOfMonth = dates.length > 1 && dates.every((d) => d.getUTCDate() === 1);
  const years = new Set(dates.map((d) => d.getUTCFullYear()));
  const opts: Intl.DateTimeFormatOptions = allFirstOfMonth
    ? { month: "short", year: years.size > 1 ? "2-digit" : undefined, timeZone: "UTC" }
    : { day: "numeric", month: "short", year: years.size > 1 ? "2-digit" : undefined, timeZone: "UTC" };
  const fmt = new Intl.DateTimeFormat(undefined, opts);
  return (v: string) => {
    const d = new Date(v);
    return Number.isNaN(d.getTime()) ? v : fmt.format(d);
  };
}

export function humanize(column: string): string {
  const s = column.replace(/_/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

// Clean axis ticks: 0, 5K, 10K…
export function niceTicks(max: number, count = 4): number[] {
  if (max <= 0) return [0];
  const raw = max / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
  const ticks = [];
  for (let t = 0; t <= max + step * 0.001; t += step) ticks.push(t);
  if (ticks[ticks.length - 1] < max) ticks.push(ticks[ticks.length - 1] + step);
  return ticks;
}

// "Mon 16 Nov, 08:00" in the workspace time zone
export function formatWhen(iso: string | null, tz: string): string {
  if (!iso) return "-";
  return new Intl.DateTimeFormat(undefined, {
    weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: tz,
  }).format(new Date(iso));
}
