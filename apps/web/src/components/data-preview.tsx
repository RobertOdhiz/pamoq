"use client";

import { ChevronLeft, ChevronRight, Columns3, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { api, type Cell, type ColumnType } from "@/lib/api";
import { Alert, Button, Skeleton } from "@/components/ui";
import { ViewToggle, useListView } from "@/components/view-toggle";

type Page = {
  total: number; offset: number; limit: number; rows: Cell[][];
  columns: { name: string; label: string; type: ColumnType; analysed: boolean }[];
};
const PAGE = 50;
const isNumber = (t: ColumnType) => t === "integer" || t === "decimal";

function show(v: Cell, t: ColumnType): string {
  if (v === null || v === "") return "";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "number" && isNumber(t)) return v.toLocaleString();
  return String(v);
}

// The rows as pamoq stored them, for any dataset (uploads and synced sheets alike).
export function DataPreview({ datasetId, version }: { datasetId: string; version: string }) {
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<Page | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useListView("data-preview", "table");
  const [columnQuery, setColumnQuery] = useState("");
  const [hiddenColumns, setHiddenColumns] = useState<string[]>([]);

  useEffect(() => {
    let stop = false;
    api<Page>(`/datasets/${datasetId}/rows?limit=${PAGE}&offset=${offset}`)
      .then((p) => { if (!stop) { setPage(p); setError(null); } })
      .catch((e) => { if (!stop) setError(e instanceof Error ? e.message : "Couldn't load the rows"); });
    return () => { stop = true; };
  }, [datasetId, offset, version]);

  if (error) return <Alert>{error}</Alert>;
  if (!page) return <div role="status" aria-label="Loading rows" className="flex flex-col gap-2">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-8 w-full" />)}</div>;

  const from = page.total ? offset + 1 : 0;
  const to = Math.min(offset + page.rows.length, page.total);
  const visibleColumns = page.columns.map((column, index) => ({ column, index })).filter(({ column }) => !hiddenColumns.includes(column.name));
  const matchingColumns = page.columns.filter((column) => `${column.label} ${column.name}`.toLowerCase().includes(columnQuery.toLowerCase()));
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface p-3"><div><p className="text-sm font-semibold">Data preview</p><p className="text-xs text-muted">{page.total.toLocaleString()} rows · {visibleColumns.length} of {page.columns.length} columns shown</p></div><div className="flex items-center gap-2"><details className="relative"><summary className="flex cursor-pointer list-none items-center gap-2 rounded-lg border border-line px-3 py-2 text-xs font-medium [&::-webkit-details-marker]:hidden"><Columns3 className="h-4 w-4" aria-hidden />Columns</summary><div className="absolute right-0 z-20 mt-2 w-72 max-w-[85vw] rounded-xl border border-line bg-surface p-3 shadow-lg"><label className="relative block"><Search className="absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" aria-hidden /><span className="sr-only">Find columns</span><input value={columnQuery} onChange={(e) => setColumnQuery(e.target.value)} placeholder="Find a column" className="w-full rounded-lg border border-line bg-background py-2 pl-8 pr-2 text-xs" /></label><div className="mt-2 flex gap-3 text-xs"><button type="button" className="text-accent hover:underline" onClick={() => setHiddenColumns([])}>Show all</button><button type="button" className="text-accent hover:underline" onClick={() => setHiddenColumns(page.columns.map((c) => c.name))}>Hide all</button></div><div className="mt-2 max-h-56 overflow-y-auto">{matchingColumns.map((column) => <label key={column.name} className="flex cursor-pointer items-center gap-2 py-1 text-xs"><input type="checkbox" checked={!hiddenColumns.includes(column.name)} onChange={(e) => setHiddenColumns((current) => e.target.checked ? current.filter((name) => name !== column.name) : [...current, column.name])} className="accent-[var(--accent)]" /><span className="truncate">{column.label}</span></label>)}</div></div></details><ViewToggle view={view} onChange={setView} label="Show rows as" /></div></div>
      {visibleColumns.length === 0 && <p className="rounded-xl border border-dashed border-line p-5 text-sm text-muted">All columns are hidden. Use Columns to show the fields you want to inspect.</p>}
      {visibleColumns.length > 0 && (view === "table" ? <div tabIndex={0} role="region" aria-label="Data rows, scrollable"
        className="max-h-[70vh] overflow-auto rounded-2xl border border-line bg-surface">
        <table className="w-full min-w-max border-collapse text-sm">
          <caption className="sr-only">Rows {from} to {to} of {page.total}</caption>
          <thead className="sticky top-0 z-10 bg-surface">
            <tr>
              <th scope="col" className="border-b border-line px-3 py-2 text-right font-medium text-muted">#</th>
              {visibleColumns.map(({ column: c }) => (
                <th key={c.name} scope="col" title={c.analysed ? undefined : "Not used in analysis"}
                  className={`border-b border-line px-3 py-2 font-medium ${isNumber(c.type) ? "text-right" : "text-left"} ${c.analysed ? "" : "text-muted"}`}>
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {page.rows.map((r, i) => (
              <tr key={offset + i} className="border-b border-line last:border-0">
                <td className="px-3 py-1.5 text-right text-muted tabular-nums">{(offset + i + 1).toLocaleString()}</td>
                {visibleColumns.map(({ column: c, index: j }) => {
                  const v = r[j];
                  return (
                    <td key={j} className={`max-w-72 truncate px-3 py-1.5 ${isNumber(c.type) ? "text-right tabular-nums" : ""} ${c.analysed ? "" : "text-muted"}`}
                      title={typeof v === "string" && v.length > 40 ? v : undefined}>
                      {show(v, c.type)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div> : <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{page.rows.map((row, i) => <article key={offset + i} className="rounded-xl border border-line bg-surface p-4"><h3 className="mb-3 text-xs font-semibold text-muted">Row {(offset + i + 1).toLocaleString()}</h3><dl className="flex flex-col gap-2">{visibleColumns.map(({ column, index }) => <div key={column.name} className="flex min-w-0 items-start justify-between gap-3 text-xs"><dt className="shrink-0 text-muted">{column.label}</dt><dd className="min-w-0 break-words text-right font-medium">{show(row[index], column.type) || "—"}</dd></div>)}</dl></article>)}</div>)}
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="text-muted tabular-nums">Rows {from.toLocaleString()}–{to.toLocaleString()} of {page.total.toLocaleString()} · greyed columns aren&apos;t used in analysis</span>
        <span className="flex gap-2">
          <Button variant="secondary" className="px-3 py-1.5" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
            <ChevronLeft className="h-4 w-4" aria-hidden /> Previous
          </Button>
          <Button variant="secondary" className="px-3 py-1.5" disabled={to >= page.total} onClick={() => setOffset(offset + PAGE)}>
            Next <ChevronRight className="h-4 w-4" aria-hidden />
          </Button>
        </span>
      </div>
    </div>
  );
}
