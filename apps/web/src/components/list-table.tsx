"use client";

import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";

export type ListColumn<T> = {
  key: string;
  label: string;
  numeric?: boolean;                      // right-aligned, tabular figures
  sortValue?: (row: T) => string | number | null;
  render: (row: T) => ReactNode;
  hideBelow?: "sm" | "md" | "lg";         // drop less important columns on small screens
  nowrap?: boolean;                       // short values (dates, statuses, buttons) stay on one line
  align?: "right";
};

const HIDE = { sm: "hidden sm:table-cell", md: "hidden md:table-cell", lg: "hidden lg:table-cell" };

// The table half of a cards/table toggle: sortable by any column, readable at any width.
export function ListTable<T>({ rows, columns, rowKey, caption, initialSort }: {
  rows: T[]; columns: ListColumn<T>[]; rowKey: (row: T) => string; caption: string;
  initialSort?: { key: string; dir: "asc" | "desc" };
}) {
  const [sort, setSort] = useState(initialSort ?? null);

  const sorted = useMemo(() => {
    const col = columns.find((c) => c.key === sort?.key);
    if (!col?.sortValue || !sort) return rows;
    const get = col.sortValue;
    return [...rows].sort((a, b) => {
      const x = get(a), y = get(b);
      if (x === y) return 0;
      if (x === null) return 1;
      if (y === null) return -1;
      const r = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
      return sort.dir === "asc" ? r : -r;
    });
  }, [rows, columns, sort]);

  return (
    <div className="overflow-x-auto rounded-2xl border border-line bg-surface">
      <table className="w-full border-collapse text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-line">
            {columns.map((c) => {
              const active = sort?.key === c.key;
              const ariaSort = active ? (sort!.dir === "asc" ? "ascending" : "descending") : "none";
              const Icon = active ? (sort!.dir === "asc" ? ArrowUp : ArrowDown) : ChevronsUpDown;
              return (
                <th key={c.key} scope="col" aria-sort={c.sortValue ? ariaSort : undefined}
                  className={`whitespace-nowrap px-4 py-2.5 font-medium text-muted ${c.numeric || c.align === "right" ? "text-right" : "text-left"} ${c.hideBelow ? HIDE[c.hideBelow] : ""}`}>
                  {c.sortValue ? (
                    <button type="button" onClick={() => setSort({ key: c.key, dir: active && sort!.dir === "asc" ? "desc" : "asc" })}
                      className={`inline-flex items-center gap-1 rounded hover:text-foreground ${active ? "text-foreground" : ""}`}>
                      {c.label}<Icon className="h-3.5 w-3.5" aria-hidden />
                    </button>
                  ) : c.label}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row) => (
            <tr key={rowKey(row)} className="border-b border-line last:border-0 hover:bg-background">
              {columns.map((c) => (
                <td key={c.key} className={`px-4 py-3 align-middle ${c.numeric ? "text-right tabular-nums" : ""} ${c.nowrap ? "whitespace-nowrap" : ""} ${c.hideBelow ? HIDE[c.hideBelow] : ""}`}>
                  {c.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
