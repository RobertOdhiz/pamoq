"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useState } from "react";
import { api, type Cell, type ColumnType } from "@/lib/api";
import { Alert, Button, Skeleton } from "@/components/ui";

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
  return (
    <div className="flex flex-col gap-3">
      <div tabIndex={0} role="region" aria-label="Data rows, scrollable"
        className="max-h-[70vh] overflow-auto rounded-2xl border border-line bg-surface">
        <table className="w-full min-w-max border-collapse text-sm">
          <caption className="sr-only">Rows {from} to {to} of {page.total}</caption>
          <thead className="sticky top-0 z-10 bg-surface">
            <tr>
              <th scope="col" className="border-b border-line px-3 py-2 text-right font-medium text-muted">#</th>
              {page.columns.map((c) => (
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
                {r.map((v, j) => {
                  const c = page.columns[j];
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
      </div>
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
