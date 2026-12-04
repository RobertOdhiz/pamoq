"use client";

import { BarChart3, Hash, LineChart, PieChart, Table2 } from "lucide-react";
import type { AnswerColumn, ChartKind, ChartView } from "@/lib/api";

const KINDS: { id: ChartKind; label: string; icon: typeof BarChart3 }[] = [
  { id: "number", label: "Number", icon: Hash },
  { id: "bar", label: "Bars", icon: BarChart3 },
  { id: "line", label: "Line", icon: LineChart },
  { id: "pie", label: "Share", icon: PieChart },
  { id: "table", label: "Table", icon: Table2 },
];

// Full control over a chart: its type, which column goes along the axis, which numbers are plotted.
export function ChartControls({ columns, value, onChange }: {
  columns: AnswerColumn[]; value: Required<Pick<ChartView, "chart">> & ChartView; onChange: (v: ChartView & { chart: ChartKind }) => void;
}) {
  const numbers = columns.filter((c) => c.kind === "number");
  const axis = columns;
  const ySel = value.y?.length ? value.y : numbers.map((c) => c.name);
  return (
    <div className="flex flex-wrap items-end gap-x-4 gap-y-2 rounded-lg border border-line bg-background p-2.5 text-xs">
      <div role="radiogroup" aria-label="Chart type" className="flex rounded-md border border-line p-0.5">
        {KINDS.map((k) => (
          <button key={k.id} type="button" role="radio" aria-checked={value.chart === k.id} title={k.label}
            onClick={() => onChange({ ...value, chart: k.id })}
            className={`flex items-center gap-1 rounded px-2 py-1 ${value.chart === k.id ? "bg-accent text-white" : "text-muted hover:text-foreground"}`}>
            <k.icon className="h-3.5 w-3.5" aria-hidden /><span className="hidden sm:inline">{k.label}</span>
          </button>
        ))}
      </div>
      {value.chart !== "table" && value.chart !== "number" && (
        <label className="flex flex-col gap-1">
          <span className="text-muted">Along the axis</span>
          <select value={value.x ?? ""} onChange={(e) => onChange({ ...value, x: e.target.value || null })}
            className="rounded-md border border-line bg-surface px-2 py-1">
            <option value="">Automatic</option>
            {axis.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
          </select>
        </label>
      )}
      {value.chart !== "table" && numbers.length > 1 && (
        <fieldset className="flex flex-col gap-1">
          <legend className="mb-1 text-muted">Numbers shown</legend>
          <span className="flex flex-wrap gap-x-3 gap-y-1">
            {numbers.map((c) => (
              <label key={c.name} className="flex items-center gap-1">
                <input type="checkbox" className="accent-[var(--accent)]" checked={ySel.includes(c.name)}
                  disabled={ySel.length === 1 && ySel.includes(c.name)}
                  onChange={(e) => onChange({ ...value, y: e.target.checked ? [...ySel, c.name] : ySel.filter((n) => n !== c.name) })} />
                {c.name}
              </label>
            ))}
          </span>
        </fieldset>
      )}
    </div>
  );
}
