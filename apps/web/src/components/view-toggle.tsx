"use client";

import { LayoutGrid, Rows3 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

export type ListView = "cards" | "table";

// Cards for browsing, a table for scanning and comparing. The choice is remembered per list.
export function useListView(key: string, initial: ListView = "cards"): [ListView, (v: ListView) => void] {
  const [view, setView] = useState<ListView>(initial);
  useEffect(() => {
    try {
      const saved = localStorage.getItem(`pamoq:view:${key}`);
      // eslint-disable-next-line react-hooks/set-state-in-effect -- browser-only preference after mount
      if (saved === "cards" || saved === "table") setView(saved);
    } catch { /* storage blocked: keep the default */ }
  }, [key]);
  const set = useCallback((v: ListView) => {
    setView(v);
    try { localStorage.setItem(`pamoq:view:${key}`, v); } catch { /* not critical */ }
  }, [key]);
  return [view, set];
}

const OPTIONS = [
  { id: "cards" as const, label: "Cards", icon: LayoutGrid },
  { id: "table" as const, label: "Table", icon: Rows3 },
];

export function ViewToggle({ view, onChange, label = "View as" }: { view: ListView; onChange: (v: ListView) => void; label?: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex rounded-lg border border-line p-0.5"
      onKeyDown={(e) => {
        if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) {
          e.preventDefault();
          const next = view === "cards" ? "table" : "cards";
          onChange(next);
          (e.currentTarget.querySelector(`[data-view="${next}"]`) as HTMLElement | null)?.focus();
        }
      }}>
      {OPTIONS.map((o) => {
        const active = view === o.id;
        return (
          <button key={o.id} type="button" role="radio" aria-checked={active} data-view={o.id}
            tabIndex={active ? 0 : -1} onClick={() => onChange(o.id)} title={o.label}
            className={`flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs ${active ? "bg-background font-medium text-foreground" : "text-muted hover:text-foreground"}`}>
            <o.icon className="h-4 w-4" aria-hidden />
            <span className="hidden sm:inline">{o.label}</span>
            <span className="sr-only sm:hidden">{o.label}</span>
          </button>
        );
      })}
    </div>
  );
}
