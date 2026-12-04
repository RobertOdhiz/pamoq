"use client";

// Charts for answers. Follows the dataviz method: form picked by the data's job, categorical colors
// in fixed order (validated for both themes in globals.css), thin marks, hairline grid,
// hover layer, and a table view for everything.

import { useEffect, useMemo, useRef, useState } from "react";
import type { AnswerColumn, ChartKind, Cell } from "@/lib/api";
import { dateFormatter, formatNumber, humanize, niceTicks } from "@/lib/format";

const SERIES = Array.from({ length: 8 }, (_, i) => `var(--series-${i + 1})`);
const MAX_BARS = 20;

// x / y: the person's choice of columns (category or date axis, and the numbers to plot)
type Props = { chart: ChartKind; columns: AnswerColumn[]; rows: Cell[][]; x?: string | null; y?: string[] | null };

/** Keep only the chosen columns, X first, so every chart type reads them the same way. */
export function pickColumns(columns: AnswerColumn[], rows: Cell[][], x?: string | null, y?: string[] | null) {
  const xi = x ? columns.findIndex((c) => c.name === x) : -1;
  const yi = (y ?? []).map((n) => columns.findIndex((c) => c.name === n)).filter((i) => i >= 0);
  if (xi < 0 && !yi.length) return { columns, rows };
  const keep = [...(xi >= 0 ? [xi] : columns.map((c, i) => (c.kind !== "number" ? i : -1)).filter((i) => i >= 0).slice(0, 1)),
    ...(yi.length ? yi : columns.map((c, i) => (c.kind === "number" ? i : -1)).filter((i) => i >= 0))];
  const uniq = [...new Set(keep)];
  return { columns: uniq.map((i) => columns[i]), rows: rows.map((r) => uniq.map((i) => r[i])) };
}

function roles(columns: AnswerColumn[]) {
  const dim = columns.findIndex((c) => c.kind !== "number");
  const measures = columns.map((c, i) => (c.kind === "number" ? i : -1)).filter((i) => i >= 0);
  const date = columns.findIndex((c) => c.kind === "date");
  const text = columns.findIndex((c) => c.kind === "text");
  return { dim, measures, date, text };
}

export function AnswerChart({ chart, columns: allColumns, rows: allRows, x, y }: Props) {
  const { columns, rows } = chart === "table" ? { columns: allColumns, rows: allRows } : pickColumns(allColumns, allRows, x, y);
  if (!rows.length) return <p className="py-6 text-center text-muted">No rows matched.</p>;
  const r = roles(columns);
  if (chart === "number") return <HeroNumber columns={columns} row={rows[0]} />;
  if (chart === "line" && r.date >= 0 && r.measures.length) return <LineChart columns={columns} rows={rows} />;
  if (chart === "pie" && r.dim >= 0 && r.measures.length) return <ShareBar columns={columns} rows={rows} />;
  const texts = columns.map((c, i) => (c.kind !== "number" ? i : -1)).filter((i) => i >= 0);
  if (chart === "bar" && texts.length === 2 && r.measures.length) return <GroupedBars columns={columns} rows={rows} dim={texts[0]} series={texts[1]} />;
  if (chart === "bar" && r.dim >= 0 && r.measures.length) return <BarList columns={columns} rows={rows} />;
  return <DataTable columns={columns} rows={rows} />;
}

function HeroNumber({ columns, row }: { columns: AnswerColumn[]; row: Cell[] }) {
  const { dim, measures } = roles(columns);
  const m = measures[0] ?? 0;
  const pct = /(rate|percent|pct|share|ratio)/i.test(columns[m].name) && Math.abs(Number(row[m])) <= 100;
  return (
    <div className="flex flex-col gap-1 py-2">
      {dim >= 0 && <span className="text-2xl font-semibold">{String(row[dim])}</span>}
      <span className={`${dim >= 0 ? "text-lg text-muted" : "text-5xl font-semibold tracking-tight"} tabular-nums`}>
        {formatNumber(row[m])}{pct ? "%" : ""}
      </span>
      <span className="text-sm text-muted">{humanize(columns[m].name)}</span>
    </div>
  );
}

// Horizontal bars: category labels stay readable at any length. Value at the bar tip.
function BarList({ columns, rows }: { columns: AnswerColumn[]; rows: Cell[][] }) {
  const { dim, measures } = roles(columns);
  const m = measures[0];
  const shown = rows.slice(0, MAX_BARS);
  const max = Math.max(...shown.map((r) => Math.abs(Number(r[m]) || 0)), 1);
  const fmtDim = columns[dim].kind === "date" ? dateFormatter(shown.map((r) => String(r[dim]))) : String;
  return (
    <figure className="flex flex-col gap-2">
      <figcaption className="sr-only">{humanize(columns[m].name)} by {humanize(columns[dim].name)}</figcaption>
      <ul className="flex flex-col gap-1.5">
        {shown.map((r, i) => {
          const v = Number(r[m]) || 0;
          const label = fmtDim(String(r[dim] ?? "(empty)"));
          return (
            <li
              key={i}
              tabIndex={0}
              aria-label={`${label}: ${formatNumber(v)}`}
              className="group grid grid-cols-[minmax(5rem,10rem)_1fr] items-center gap-3 rounded-md px-1 py-0.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-accent hover:bg-background"
            >
              <span className="truncate text-right text-muted" title={label}>{label}</span>
              <span className="flex min-w-0 items-center gap-2">
                <span
                  className="h-5 shrink-0 rounded-r transition-opacity group-hover:opacity-80"
                  style={{ width: `max(2px, calc(${(Math.abs(v) / max) * 100}% - 4.5rem))`, background: SERIES[0] }}
                />
                <span className="shrink-0 tabular-nums">{formatNumber(v)}</span>
              </span>
            </li>
          );
        })}
      </ul>
      {rows.length > MAX_BARS && (
        <p className="text-xs text-muted">Showing the top {MAX_BARS} of {rows.length}. See the table for all.</p>
      )}
    </figure>
  );
}

// Long format (group, series, value), e.g. revenue by region for two datasets: one thin bar per
// series inside each group, colours in fixed order, a legend because there's more than one series.
function GroupedBars({ columns, rows, dim, series }: { columns: AnswerColumn[]; rows: Cell[][]; dim: number; series: number }) {
  const m = roles(columns).measures[0];
  const names = [...new Set(rows.map((r) => String(r[series] ?? "(empty)")))].slice(0, 6);
  const groups = new Map<string, Map<string, number>>();
  for (const r of rows) {
    const g = String(r[dim] ?? "(empty)");
    if (!groups.has(g)) groups.set(g, new Map());
    groups.get(g)!.set(String(r[series] ?? "(empty)"), Number(r[m]) || 0);
  }
  const shown = [...groups.entries()].slice(0, MAX_BARS);
  const max = Math.max(...shown.flatMap(([, v]) => [...v.values()].map(Math.abs)), 1);
  const fmtDim = columns[dim].kind === "date" ? dateFormatter(shown.map(([g]) => g)) : String;
  return (
    <figure className="flex flex-col gap-3">
      <figcaption className="sr-only">{humanize(columns[m].name)} by {humanize(columns[dim].name)} for {names.join(", ")}</figcaption>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted" aria-hidden>
        {names.map((n, i) => (
          <li key={n} className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: SERIES[i] }} />{n}</li>
        ))}
      </ul>
      <ul className="flex flex-col gap-3">
        {shown.map(([g, vals]) => (
          <li key={g} tabIndex={0} className="grid grid-cols-[minmax(5rem,10rem)_1fr] items-start gap-3 rounded-md px-1 py-0.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-accent"
            aria-label={`${fmtDim(g)}: ${names.map((n) => `${n} ${formatNumber(vals.get(n) ?? 0)}`).join(", ")}`}>
            <span className="truncate pt-0.5 text-right text-muted" title={g}>{fmtDim(g)}</span>
            <span className="flex min-w-0 flex-col gap-[2px]">
              {names.map((n, i) => {
                const v = vals.get(n);
                return (
                  <span key={n} className="flex min-w-0 items-center gap-2" title={`${n}: ${v == null ? "no data" : formatNumber(v)}`}>
                    <span className="h-3 shrink-0 rounded-r" style={{ width: `max(2px, calc(${(Math.abs(v ?? 0) / max) * 100}% - 4.5rem))`, background: SERIES[i], opacity: v == null ? 0.25 : 1 }} />
                    <span className="shrink-0 text-xs tabular-nums text-muted">{v == null ? "–" : formatNumber(v)}</span>
                  </span>
                );
              })}
            </span>
          </li>
        ))}
      </ul>
    </figure>
  );
}

// One whole split into parts: a tall segmented bar instead of a pie (lengths compare better than angles).
function ShareBar({ columns, rows }: { columns: AnswerColumn[]; rows: Cell[][] }) {
  const { dim, measures } = roles(columns);
  const m = measures[0];
  const parts = rows.slice(0, 8).map((r) => ({ name: String(r[dim] ?? "(empty)"), value: Math.max(0, Number(r[m]) || 0) }));
  const total = parts.reduce((s, p) => s + p.value, 0) || 1;
  const ref = useRef<HTMLDivElement>(null);
  const width = useWidth(ref);
  return (
    <figure className="flex flex-col gap-3 py-2">
      <div ref={ref} className="flex h-7 w-full gap-[2px]" role="img"
        aria-label={parts.map((p) => `${p.name} ${Math.round((p.value / total) * 100)}%`).join(", ")}>
        {parts.map((p, i) => {
          const share = p.value / total;
          const pct = `${Math.round(share * 100)}%`;
          const fits = share * width > pct.length * 8 + 12;
          return p.value > 0 ? (
            <div key={p.name} title={`${p.name}: ${formatNumber(p.value)} (${pct})`}
              className="flex items-center rounded px-1.5 text-xs font-medium"
              style={{ width: `${share * 100}%`, background: SERIES[i], color: i === 3 ? "#0b0b0b" : "#ffffff" }}>
              {fits ? pct : null}
            </div>
          ) : null;
        })}
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
        {parts.map((p, i) => (
          <li key={p.name} className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: SERIES[i] }} />
            {p.name}
          </li>
        ))}
      </ul>
    </figure>
  );
}

function useWidth(ref: React.RefObject<HTMLElement | null>) {
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, [ref]);
  return w;
}

type Series = { name: string; points: { x: string; y: number }[] };

function toSeries(columns: AnswerColumn[], rows: Cell[][]): { xs: string[]; series: Series[]; measure: string } {
  const { date, text, measures } = roles(columns);
  const m = measures[0];
  const xs = [...new Set(rows.map((r) => String(r[date])))].sort();
  if (text >= 0) {
    // Long format (date, category, value) → one line per category, biggest first, max 8
    const byName = new Map<string, Map<string, number>>();
    for (const r of rows) {
      const name = String(r[text] ?? "(empty)");
      if (!byName.has(name)) byName.set(name, new Map());
      byName.get(name)!.set(String(r[date]), Number(r[m]) || 0);
    }
    const series = [...byName.entries()]
      .map(([name, vals]) => ({ name, total: [...vals.values()].reduce((a, b) => a + b, 0), vals }))
      .sort((a, b) => b.total - a.total)
      .slice(0, 8)
      .map(({ name, vals }) => ({ name, points: xs.filter((x) => vals.has(x)).map((x) => ({ x, y: vals.get(x)! })) }));
    return { xs, series, measure: columns[m].name };
  }
  // Wide format: each numeric column is a series
  const series = measures.slice(0, 8).map((mi) => ({
    name: humanize(columns[mi].name),
    points: rows.map((r) => ({ x: String(r[date]), y: Number(r[mi]) || 0 })),
  }));
  return { xs, series, measure: columns[m].name };
}

function LineChart({ columns, rows }: { columns: AnswerColumn[]; rows: Cell[][] }) {
  const { xs, series, measure } = useMemo(() => toSeries(columns, rows), [columns, rows]);
  const ref = useRef<HTMLDivElement>(null);
  const width = useWidth(ref);
  const [hover, setHover] = useState<number | null>(null);
  const H = 240, pad = { l: 48, r: series.length === 1 ? 64 : 16, t: 12, b: 28 };
  const W = Math.max(width, 280);
  const yMax = Math.max(...series.flatMap((s) => s.points.map((p) => p.y)), 0);
  const ticks = niceTicks(yMax);
  const top = ticks[ticks.length - 1] || 1;
  const fmtX = dateFormatter(xs);
  const x = (i: number) => pad.l + (xs.length < 2 ? 0 : (i / (xs.length - 1)) * (W - pad.l - pad.r));
  const y = (v: number) => pad.t + (1 - v / top) * (H - pad.t - pad.b);
  const xIndex = new Map(xs.map((v, i) => [v, i]));
  const labelEvery = Math.max(1, Math.ceil(xs.length / Math.max(2, Math.floor((W - pad.l - pad.r) / 80))));
  const single = series.length === 1;

  function onMove(e: React.PointerEvent<SVGSVGElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    const px = e.clientX - rect.left;
    const i = Math.round(((px - pad.l) / (W - pad.l - pad.r)) * (xs.length - 1));
    setHover(Math.min(xs.length - 1, Math.max(0, i)));
  }

  return (
    <figure className="flex flex-col gap-2">
      {!single && (
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
          {series.map((s, i) => (
            <li key={s.name} className="flex items-center gap-1.5">
              <span className="h-0.5 w-3 rounded" style={{ background: SERIES[i] }} />{s.name}
            </li>
          ))}
        </ul>
      )}
      <div ref={ref} className="relative w-full">
        {width > 0 && (
          <svg width={W} height={H} role="img" tabIndex={0}
            aria-label={`${humanize(measure)} over time, ${xs.length} points. Use the left and right arrow keys to read values.`}
            onPointerMove={onMove} onPointerLeave={() => setHover(null)}
            onFocus={() => setHover((h) => h ?? xs.length - 1)} onBlur={() => setHover(null)}
            onKeyDown={(e) => {
              if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                e.preventDefault();
                setHover((h) => Math.min(xs.length - 1, Math.max(0, (h ?? 0) + (e.key === "ArrowRight" ? 1 : -1))));
              } else if (e.key === "Home") { e.preventDefault(); setHover(0); }
              else if (e.key === "End") { e.preventDefault(); setHover(xs.length - 1); }
            }}
            className="block touch-none rounded-md">
            {ticks.map((t) => (
              <g key={t}>
                <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} style={{ stroke: t === 0 ? "var(--chart-axis)" : "var(--chart-grid)" }} strokeWidth={1} />
                <text x={pad.l - 8} y={y(t)} dy="0.32em" textAnchor="end" fontSize={11} style={{ fill: "var(--chart-muted)" }}>
                  {formatNumber(t, true)}
                </text>
              </g>
            ))}
            {xs.map((v, i) => i % labelEvery === 0 && (
              <text key={v} x={x(i)} y={H - 8} textAnchor="middle" fontSize={11} style={{ fill: "var(--chart-muted)" }}>{fmtX(v)}</text>
            ))}
            {series.map((s, si) => {
              const d = s.points.map((p, i) => `${i ? "L" : "M"}${x(xIndex.get(p.x)!)},${y(p.y)}`).join("");
              const last = s.points[s.points.length - 1];
              return (
                <g key={s.name}>
                  {single && s.points.length > 1 && (
                    <path d={`${d}L${x(xIndex.get(last.x)!)},${y(0)}L${x(xIndex.get(s.points[0].x)!)},${y(0)}Z`}
                      style={{ fill: SERIES[si] }} opacity={0.1} />
                  )}
                  <path d={d} fill="none" style={{ stroke: SERIES[si] }} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                  {last && (
                    <circle cx={x(xIndex.get(last.x)!)} cy={y(last.y)} r={4} style={{ fill: SERIES[si], stroke: "var(--surface)" }} strokeWidth={2} />
                  )}
                  {single && last && (
                    <text x={x(xIndex.get(last.x)!) + 8} y={y(last.y)} dy="0.32em" fontSize={12} style={{ fill: "var(--foreground)" }}>
                      {formatNumber(last.y, true)}
                    </text>
                  )}
                </g>
              );
            })}
            {hover !== null && (
              <g pointerEvents="none">
                <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} style={{ stroke: "var(--chart-muted)" }} strokeWidth={1} />
                {series.map((s, si) => {
                  const p = s.points.find((pt) => pt.x === xs[hover]);
                  return p ? <circle key={s.name} cx={x(hover)} cy={y(p.y)} r={4} style={{ fill: SERIES[si], stroke: "var(--surface)" }} strokeWidth={2} /> : null;
                })}
              </g>
            )}
          </svg>
        )}
        <p className="sr-only" aria-live="polite">
          {hover !== null ? `${fmtX(xs[hover])}: ${series.map((s) => {
            const p = s.points.find((pt) => pt.x === xs[hover]);
            return `${p ? formatNumber(p.y) : "no value"} ${single ? humanize(measure) : s.name}`;
          }).join(", ")}` : ""}
        </p>
        {hover !== null && (
          <div className="pointer-events-none absolute top-2 z-10 min-w-36 rounded-lg border border-line bg-surface px-3 py-2 text-sm shadow-lg"
            style={{ left: Math.min(x(hover) + 12, W - 160) }}>
            <p className="mb-1 text-xs text-muted">{fmtX(xs[hover])}</p>
            {series.map((s, si) => {
              const p = s.points.find((pt) => pt.x === xs[hover]);
              return (
                <p key={s.name} className="flex items-center gap-2">
                  <span className="h-0.5 w-3 rounded" style={{ background: SERIES[si] }} />
                  <span className="font-semibold tabular-nums">{p ? formatNumber(p.y) : "-"}</span>
                  <span className="truncate text-muted">{single ? humanize(measure) : s.name}</span>
                </p>
              );
            })}
          </div>
        )}
      </div>
    </figure>
  );
}

export function DataTable({ columns, rows }: { columns: AnswerColumn[]; rows: Cell[][] }) {
  const fmts = columns.map((c, i) => (c.kind === "date" ? dateFormatter(rows.map((r) => String(r[i]))) : null));
  return (
    <div className="max-h-96 overflow-auto rounded-lg border border-line">
      <table className="w-full border-collapse text-sm">
        <thead className="sticky top-0 bg-background">
          <tr>
            {columns.map((c) => (
              <th key={c.name} className={`border-b border-line px-3 py-2 font-medium ${c.kind === "number" ? "text-right" : "text-left"}`}>
                {humanize(c.name)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-line last:border-0">
              {r.map((v, j) => (
                <td key={j} className={`px-3 py-1.5 ${columns[j].kind === "number" ? "text-right tabular-nums" : ""}`}>
                  {v == null ? <span className="text-muted">-</span> : fmts[j] ? fmts[j]!(String(v)) : columns[j].kind === "number" ? formatNumber(v) : String(v)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
