"use client";

import { ChevronDown, Sparkles } from "lucide-react";
import { useMemo, useState } from "react";
import type { ColumnType, Preview, PreviewRow } from "@/lib/api";
import { Alert, Button, Spinner } from "@/components/ui";
import { ROLE_LABELS } from "@/lib/roles";

export const TYPE_LABELS: Record<ColumnType, string> = {
  text: "Text", integer: "Whole number", decimal: "Number", boolean: "Yes / No", date: "Date", timestamp: "Date & time",
};

export type Choice = { include: boolean; label: string; type: ColumnType; clean: boolean; analyse: boolean };
export type ReviewResult = { name: string; columns: Choice[]; remove_duplicates: boolean };

const isNumber = (t: ColumnType) => t === "integer" || t === "decimal";

function show(v: unknown, type: ColumnType): string {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "number" && isNumber(type)) return v.toLocaleString();
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return String(v);
}

// Step 2 of an upload: see what pamoq cleaned, undo anything, rename/retype/drop columns.
export function DataReview({ preview, busy, error, onCreate, onCancel }: {
  preview: Preview; busy: boolean; error: string | null;
  onCreate: (r: ReviewResult) => void; onCancel: () => void;
}) {
  const [name, setName] = useState(preview.suggested_name);
  const [choices, setChoices] = useState<Choice[]>(() =>
    preview.columns.map((c) => ({ include: true, label: c.label, type: c.type, clean: true, analyse: c.analyse })));
  const [removeDuplicates, setRemoveDuplicates] = useState(false);
  const [view, setView] = useState<"all" | "changed">("all");

  const cleaned = preview.columns.map((c, i) => ({ c, i })).filter(({ c }) => c.cleaning.steps.length > 0);
  const applied = cleaned.filter(({ i }) => choices[i].include && choices[i].clean);
  const totalCells = applied.reduce((n, { c }) => n + c.cleaning.changed_cells, 0);
  const rows: PreviewRow[] = view === "changed" ? preview.changed_rows : preview.rows;
  const kept = choices.filter((c) => c.include).length;
  const analysed = choices.filter((c) => c.include && c.analyse).length;

  const update = (i: number, patch: Partial<Choice>) => setChoices((cs) => cs.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  // Undoing a column's cleaning also restores its original type (e.g. text instead of number)
  const toggleClean = (i: number, on: boolean) =>
    update(i, { clean: on, type: on ? preview.columns[i].type : preview.columns[i].original_type });

  const duplicateNote = useMemo(() => preview.duplicate_rows > 0
    ? `${preview.duplicate_rows.toLocaleString()} row${preview.duplicate_rows === 1 ? " is an exact copy" : "s are exact copies"} of another row.` : null,
  [preview.duplicate_rows]);

  return (
    <section aria-labelledby="review-title" className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h2 id="review-title" className="text-lg font-semibold">Check your data</h2>
        <p className="text-sm text-muted">
          {preview.row_count.toLocaleString()} rows and {preview.columns.length} columns in{" "}
          <span className="font-medium text-foreground">{preview.filename}</span>. Confirm the dataset name and review the proposed changes.
        </p>
      </div>

      <label className="flex max-w-md flex-col gap-1.5 text-sm">
        <span className="font-medium">Dataset name</span>
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100}
          className="rounded-lg border border-line bg-background px-3 py-2.5 text-base outline-none focus:border-accent focus:ring-2 focus:ring-accent/20" />
      </label>

      <div role="status" className="flex items-start gap-3 rounded-xl border border-line bg-surface p-4">
        <Sparkles className="mt-0.5 size-5 shrink-0 text-accent" aria-hidden />
        <div className="space-y-1">
          <p className="font-medium">{applied.length
            ? `Cleaning will apply to ${applied.length} ${applied.length === 1 ? "column" : "columns"}`
            : "No cleaning changes will be applied"}</p>
          <p className="text-sm text-muted">
            {applied.length > 0 && `${totalCells.toLocaleString()} ${totalCells === 1 ? "cell will" : "cells will"} change. `}
            {duplicateNote && `${preview.duplicate_rows.toLocaleString()} duplicate ${preview.duplicate_rows === 1 ? "row" : "rows"} will be ${removeDuplicates ? "removed" : "kept"}. `}
            {kept} of {preview.columns.length} columns will be saved, with {analysed} used for analysis.
          </p>
        </div>
      </div>

      {(cleaned.length > 0 || duplicateNote) && (
        <details className="group rounded-xl border border-line">
          <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 rounded-xl px-4 py-2 text-sm font-medium [&::-webkit-details-marker]:hidden">
            Review cleaning and duplicates <ChevronDown className="size-4 text-muted group-open:rotate-180" aria-hidden />
          </summary>
          <ul className="flex flex-col divide-y divide-line border-t border-line">
            {cleaned.map(({ c, i }) => (
              <li key={c.name} className="flex items-start justify-between gap-4 px-3 py-2.5">
                <div className="flex min-w-0 flex-col gap-0.5 text-sm">
                  <span className="font-medium">{choices[i].label}</span>
                  <span className="text-muted">
                    {c.cleaning.steps.map((s) => s.description).join(" · ")}
                    {" · "}{c.cleaning.changed_cells.toLocaleString()} cell{c.cleaning.changed_cells === 1 ? "" : "s"}
                  </span>
                </div>
                <label className="flex shrink-0 items-center gap-2 text-sm">
                  <span className="text-muted">{choices[i].clean ? "Applied" : "Undone"}</span>
                  <input type="checkbox" role="switch" checked={choices[i].clean} disabled={!choices[i].include}
                    aria-label={`Apply cleaning to ${choices[i].label}`} onChange={(e) => toggleClean(i, e.target.checked)}
                    className="h-4 w-4 accent-[var(--accent)]" />
                </label>
              </li>
            ))}
            {duplicateNote && (
              <li className="flex items-start justify-between gap-4 px-3 py-2.5">
                <div className="flex flex-col gap-0.5 text-sm">
                  <span className="font-medium">Duplicate rows</span>
                  <span className="text-muted">{duplicateNote} Keep them if they&apos;re real repeats (e.g. two identical sales).</span>
                </div>
                <label className="flex shrink-0 items-center gap-2 text-sm">
                  <span className="text-muted">{removeDuplicates ? "Remove" : "Keep"}</span>
                  <input type="checkbox" role="switch" checked={removeDuplicates} aria-label="Remove duplicate rows"
                    onChange={(e) => setRemoveDuplicates(e.target.checked)} className="h-4 w-4 accent-[var(--accent)]" />
                </label>
              </li>
            )}
          </ul>
        </details>
      )}

      <details className="group rounded-xl border border-line">
        <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 rounded-xl px-4 py-2 text-sm font-medium [&::-webkit-details-marker]:hidden">
          Preview rows and edit columns <ChevronDown className="size-4 text-muted group-open:rotate-180" aria-hidden />
        </summary>
        <div className="flex min-w-0 flex-col gap-2 border-t border-line p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm font-medium">Preview</p>
            {preview.rows_with_changes > 0 && (
              <div role="radiogroup" aria-label="Rows to show" className="flex rounded-lg border border-line p-0.5 text-xs">
                {(["all", "changed"] as const).map((v) => (
                  <button key={v} type="button" role="radio" aria-checked={view === v} onClick={() => setView(v)}
                    className={`rounded-md px-2.5 py-1 ${view === v ? "bg-background font-medium" : "text-muted"}`}>
                    {v === "all" ? "First rows" : `Rows with changes (${preview.rows_with_changes.toLocaleString()})`}
                  </button>
                ))}
              </div>
            )}
          </div>
          <div tabIndex={0} role="region" aria-label="Data preview, scrollable"
            className="max-h-[26rem] overflow-auto rounded-lg border border-line focus-visible:ring-2 focus-visible:ring-accent">
            <table className="w-full min-w-max border-collapse text-sm">
              <thead className="sticky top-0 z-10 bg-background">
                <tr>
                  {preview.columns.map((c, i) => {
                    const ch = choices[i];
                    return (
                      <th key={c.name} scope="col" className={`min-w-40 border-b border-line px-3 py-2 align-top font-normal ${ch.include ? "" : "opacity-50"}`}>
                        <div className="flex flex-col gap-1.5">
                          <div className="flex items-center gap-2">
                            <input type="checkbox" checked={ch.include} onChange={(e) => update(i, { include: e.target.checked })}
                              aria-label={`Keep column ${ch.label}`} className="h-4 w-4 accent-[var(--accent)]" />
                            <input value={ch.label} onChange={(e) => update(i, { label: e.target.value })} maxLength={100}
                              aria-label={`Name of column ${c.label}`} disabled={!ch.include}
                              className="min-w-0 flex-1 rounded-md border border-transparent bg-transparent px-1 py-0.5 font-medium hover:border-line focus:border-accent focus:outline-none" />
                          </div>
                          <label className="flex items-center gap-2 text-xs">
                            <input type="checkbox" role="switch" checked={ch.include && ch.analyse} disabled={!ch.include}
                              onChange={(e) => update(i, { analyse: e.target.checked })}
                              aria-label={`Use ${ch.label} in analysis`} className="h-3.5 w-3.5 accent-[var(--accent)]" />
                            <span className={ch.analyse && ch.include ? "text-foreground" : "text-muted"}>Use in analysis</span>
                            <span className="rounded-full bg-line/60 px-2 py-0.5 text-[11px] text-muted" title="What pamoq detected this column holds">
                              {ROLE_LABELS[c.role]}
                            </span>
                          </label>
                          <div className="flex items-center gap-2">
                            <select aria-label={`Type of ${ch.label}`} value={ch.type} disabled={!ch.include}
                              onChange={(e) => update(i, { type: e.target.value as ColumnType })}
                              className="rounded-md border border-line bg-surface px-2 py-1 text-xs">
                              {preview.types.map((t) => <option key={t} value={t}>{TYPE_LABELS[t]}</option>)}
                            </select>
                            {c.cleaning.changed_cells > 0 && ch.clean && (
                              <span className="rounded-full bg-accent/10 px-2 py-0.5 text-[11px] font-medium text-accent">
                                Cleaned · {c.cleaning.changed_cells.toLocaleString()}
                              </span>
                            )}
                          </div>
                        </div>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.index} className="border-b border-line last:border-0">
                    {r.values.map((v, ci) => {
                      const ch = choices[ci];
                      const changed = Object.prototype.hasOwnProperty.call(r.originals, ci);
                      const original = r.originals[ci];
                      const value = changed && !ch.clean ? original : v;
                      const num = isNumber(ch.type);
                      // Highlight only real differences (e.g. not "Yes" → Yes)
                      const highlight = changed && ch.clean && ch.include && String(original ?? "") !== show(v, ch.type);
                      return (
                        <td key={ci} className={`max-w-64 px-3 py-1.5 align-top ${num ? "text-right tabular-nums" : ""} ${ch.include ? "" : "opacity-40"} ${highlight ? "bg-accent/10" : ""}`}>
                          <span className="block truncate">{show(value, ch.type) || <span className="text-muted">empty</span>}</span>
                          {highlight && (
                            <span className="block truncate text-[11px] text-muted line-through" title={`Was: ${original ?? "(empty)"}`}>
                              <span className="sr-only">Was </span>{original === null || original === "" ? "(empty)" : String(original)}
                            </span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-muted">
            {view === "all" ? `Showing the first ${rows.length} of ${preview.row_count.toLocaleString()} rows.`
              : `Showing ${rows.length} of ${preview.rows_with_changes.toLocaleString()} rows with changes.`}
          </p>
        </div>
      </details>

      {kept === 0 && <Alert>Keep at least one column.</Alert>}
      {kept > 0 && analysed === 0 && <Alert>Choose at least one column to use in analysis.</Alert>}
      {error && <Alert>{error}</Alert>}
      {/* Stays in view at the bottom of the screen: the preview above can be long */}
      <div className="sticky bottom-0 z-10 -mx-1 flex flex-wrap items-center gap-2 border-t border-line bg-background/95 px-1 py-3 backdrop-blur">
        <Button onClick={() => onCreate({ name: name.trim() || preview.suggested_name, columns: choices, remove_duplicates: removeDuplicates })}
          disabled={busy || kept === 0 || analysed === 0 || choices.some((c) => c.include && !c.label.trim())}>
          {busy && <Spinner />} Create dashboard
        </Button>
        <Button variant="secondary" onClick={onCancel} disabled={busy}>Choose another file</Button>
      </div>
    </section>
  );
}
