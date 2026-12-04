"use client";

import { ArrowRight, CheckCircle2, ChevronRight } from "lucide-react";
import { useMemo, useState } from "react";
import type { Cell, CleaningRecord as Record, CleaningStep } from "@/lib/api";
import { Badge } from "@/components/ui";

function show(v: unknown): string {
  if (v === null || v === undefined || v === "") return "empty";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "number") return v.toLocaleString();
  return String(v);
}

// A before → after pair, readable without colour: − marks the old value, + the new one.
function Diff({ was, now, from }: { was: Cell | undefined; now: Cell; from?: string }) {
  const w = show(was), n = show(now);
  return (
    <span className="flex min-w-0 flex-col gap-0.5">
      <span className={`flex items-baseline gap-1 rounded px-1.5 py-0.5 ${w === "empty" ? "text-muted" : "bg-bad/10 text-bad line-through decoration-bad/60"}`}>
        <span aria-hidden className="select-none no-underline">−</span><span className="sr-only">Was </span>
        <span className="truncate">{w}</span>
      </span>
      <span className={`flex items-baseline gap-1 rounded px-1.5 py-0.5 ${n === "empty" ? "text-muted" : "bg-ok/10 font-medium text-foreground"}`}>
        <span aria-hidden className="select-none text-ok">+</span><span className="sr-only">Now </span>
        <span className="truncate">{n}</span>
      </span>
      {from && <span className="px-1.5 text-[11px] text-muted">moved from {from}</span>}
    </span>
  );
}

// What pamoq changed when this data came in. The diff is the main thing; the summary explains it.
export function CleaningRecord({ record, focus }: { record: Record | null; focus?: string | null }) {
  // Opened from a column's "See the cells": start filtered to that column
  const [only, setOnly] = useState<number | null>(() => {
    const i = focus && record ? record.labels.indexOf(focus) : -1;
    return i >= 0 ? i : null;
  });

  const changedCols = useMemo(() => record?.columns.filter((c) => c.changed_cells > 0) ?? [], [record]);
  const labelOf = useMemo(() => {
    const m = new Map<string, string>();
    record?.source_names?.forEach((n, i) => m.set(n, record.labels[i] ?? n));
    return (n?: string) => (n ? m.get(n) ?? n : undefined);
  }, [record]);
  // "row:column index" → the column a moved value came from
  const movedFrom = useMemo(() => {
    const m = new Map<string, string>();
    if (!record) return m;
    for (const c of changedCols) {
      const ci = record.labels.indexOf(c.label);
      for (const s of c.steps) for (const e of s.examples ?? []) {
        if (s.kind === "moved" && e.from) m.set(`${e.row}:${ci}`, labelOf(e.from)!);
      }
    }
    return m;
  }, [record, changedCols, labelOf]);

  if (!record) {
    return <p className="text-sm text-muted">No cleaning record for this dataset. It was added before pamoq kept one; it will appear after the next upload or sync.</p>;
  }
  const origin = record.source === "sync" ? "on the last sync" : "when this file was uploaded";
  if (changedCols.length === 0 && record.duplicate_rows === 0) {
    return (
      <p className="flex items-center gap-2 text-sm">
        <CheckCircle2 className="h-4 w-4 text-ok" aria-hidden /> Nothing needed fixing {origin}.
      </p>
    );
  }

  const shown = changedCols.map((c) => record.labels.indexOf(c.label)).filter((i) => i >= 0);
  const cols = only === null ? shown : [only];
  const rows = record.changed_rows.filter((r) => cols.some((i) => Object.prototype.hasOwnProperty.call(r.originals, i)));
  const total = changedCols.reduce((n, c) => n + c.changed_cells, 0);

  return (
    <div className="flex flex-col gap-6">
      {/* 1. The diff: changed rows, changed columns only */}
      {shown.length > 0 && record.changed_rows.length > 0 && (
        <section aria-labelledby="diff-title" className="flex flex-col gap-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 id="diff-title" className="font-medium">
              {total.toLocaleString()} cell{total === 1 ? "" : "s"} changed in {record.rows_with_changes.toLocaleString()} of {record.row_count.toLocaleString()} rows
            </h3>
            <span className="text-xs text-muted">
              <span className="rounded bg-bad/10 px-1 text-bad line-through">− before</span>{" "}
              <span className="rounded bg-ok/10 px-1">+ after</span>
            </span>
          </div>
          <div role="group" aria-label="Show changes in" className="flex flex-wrap gap-1.5">
            {[{ i: null as number | null, label: "All changed columns" }, ...shown.map((i) => ({ i, label: record.labels[i] }))].map((o) => (
              <button key={o.label} type="button" aria-pressed={only === o.i} onClick={() => setOnly(o.i)}
                className={`rounded-full border px-3 py-1 text-sm ${only === o.i ? "border-accent bg-accent/10 font-medium text-foreground" : "border-line text-muted hover:text-foreground"}`}>
                {o.label}
              </button>
            ))}
          </div>
          <div tabIndex={0} role="region" aria-label="Changed rows, scrollable" className="max-h-[60vh] overflow-auto rounded-2xl border border-line bg-surface">
            <table className="w-full min-w-max border-collapse text-sm">
              <caption className="sr-only">Changed cells, before and after</caption>
              <thead className="sticky top-0 z-10 bg-surface">
                <tr>
                  <th scope="col" className="border-b border-line px-3 py-2 text-right font-medium text-muted">Row</th>
                  {cols.map((i) => <th key={i} scope="col" className="border-b border-line px-3 py-2 text-left font-medium">{record.labels[i]}</th>)}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.index} className="border-b border-line last:border-0">
                    <td className="px-3 py-2 text-right align-top text-muted tabular-nums">{(r.index + 1).toLocaleString()}</td>
                    {cols.map((i) => {
                      const changed = Object.prototype.hasOwnProperty.call(r.originals, i) && show(r.originals[i]) !== show(r.values[i]);
                      return (
                        <td key={i} className="max-w-64 px-2 py-1.5 align-top">
                          {changed ? <Diff was={r.originals[i]} now={r.values[i]} from={movedFrom.get(`${r.index}:${i}`)} />
                            : <span className={`block truncate px-1.5 py-0.5 ${show(r.values[i]) === "empty" ? "text-muted" : ""}`}>{show(r.values[i])}</span>}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {record.rows_with_changes > record.changed_rows.length && (
            <p className="text-xs text-muted">Showing the first {record.changed_rows.length.toLocaleString()} changed rows. Every fix is listed below.</p>
          )}
        </section>
      )}

      {/* 2. The summary: what each fix was, with the exact cells it touched */}
      <section aria-labelledby="fixes-title" className="flex flex-col gap-3">
        <h3 id="fixes-title" className="font-medium">What pamoq did {origin}</h3>
        <ul className="flex flex-col divide-y divide-line rounded-2xl border border-line bg-surface">
          {changedCols.map((c) => (
            <li key={c.label} className="flex flex-col gap-2 px-4 py-3 text-sm">
              <div className="flex items-center justify-between gap-4">
                <span className="font-medium">{c.label}</span>
                <span className="flex shrink-0 items-center gap-2">
                  <span className="text-muted tabular-nums">{c.changed_cells.toLocaleString()} cells</span>
                  {!c.applied && <Badge>Undone</Badge>}
                </span>
              </div>
              {c.steps.map((s, si) => <StepDetails key={si} step={s} labelOf={labelOf} />)}
            </li>
          ))}
          {!!record.shifted_rows && (
            <li className="px-4 py-3 text-sm">
              <span className="font-medium">Shifted rows</span>
              <p className="text-muted">{record.shifted_rows.toLocaleString()} row{record.shifted_rows === 1 ? " was" : "s were"} out of line with the headers and moved back into place.</p>
            </li>
          )}
          {record.duplicate_rows > 0 && (
            <li className="flex items-start justify-between gap-4 px-4 py-3 text-sm">
              <span className="flex flex-col gap-0.5">
                <span className="font-medium">Duplicate rows</span>
                <span className="text-muted tabular-nums">{record.duplicate_rows.toLocaleString()} exact repeat{record.duplicate_rows === 1 ? "" : "s"} found</span>
              </span>
              <Badge tone={record.duplicates_removed ? "accent" : "neutral"}>{record.duplicates_removed ? "Removed" : "Kept"}</Badge>
            </li>
          )}
        </ul>
      </section>
    </div>
  );
}

function StepDetails({ step, labelOf }: { step: CleaningStep; labelOf: (n?: string) => string | undefined }) {
  const ex = step.examples ?? [];
  if (!ex.length) return <p className="text-muted">{step.description} <span className="tabular-nums">({step.cells.toLocaleString()})</span></p>;
  return (
    <details className="group rounded-lg">
      <summary className="flex cursor-pointer list-none items-start gap-1.5 rounded-md text-muted hover:text-foreground [&::-webkit-details-marker]:hidden">
        <ChevronRight className="mt-0.5 h-4 w-4 shrink-0 transition-transform group-open:rotate-90" aria-hidden />
        <span>{step.description} <span className="tabular-nums">({step.cells.toLocaleString()})</span></span>
      </summary>
      <div className="mt-2 max-h-72 overflow-auto rounded-lg border border-line">
        <table className="w-full border-collapse text-sm">
          <thead className="sticky top-0 bg-surface">
            <tr className="text-left text-muted">
              <th scope="col" className="border-b border-line px-3 py-1.5 text-right font-medium">Row</th>
              <th scope="col" className="border-b border-line px-3 py-1.5 font-medium">Before</th>
              <th scope="col" className="border-b border-line px-3 py-1.5 font-medium"><span className="sr-only">became</span></th>
              <th scope="col" className="border-b border-line px-3 py-1.5 font-medium">After</th>
            </tr>
          </thead>
          <tbody>
            {ex.map((e, i) => (
              <tr key={i} className="border-b border-line last:border-0">
                <td className="px-3 py-1.5 text-right text-muted tabular-nums">{(e.row + 1).toLocaleString()}</td>
                <td className="max-w-56 px-3 py-1.5">
                  <span className={`inline-block max-w-full truncate rounded px-1.5 ${show(e.before) === "empty" ? "text-muted" : "bg-bad/10 text-bad line-through decoration-bad/60"}`}>{show(e.before)}</span>
                </td>
                <td className="px-1 text-muted"><ArrowRight className="h-3.5 w-3.5" aria-hidden /></td>
                <td className="max-w-56 px-3 py-1.5">
                  <span className={`inline-block max-w-full truncate rounded px-1.5 ${show(e.after) === "empty" ? "text-muted" : "bg-ok/10 font-medium"}`}>{show(e.after)}</span>
                  {(e.from || e.moved_to) && (
                    <span className="ml-1.5 text-xs text-muted">
                      {[e.from && `came from ${labelOf(e.from)}`, e.moved_to && `old value moved to ${labelOf(e.moved_to)}`].filter(Boolean).join(" · ")}
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {step.cells > ex.length && <p className="px-3 py-1.5 text-xs text-muted">First {ex.length} of {step.cells.toLocaleString()} shown.</p>}
      </div>
    </details>
  );
}
