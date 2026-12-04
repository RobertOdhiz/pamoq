"use client";

import { Check, Pencil, RefreshCw, RotateCcw, Sparkles, X } from "lucide-react";
import { useMemo, useState } from "react";
import { api, type Dataset } from "@/lib/api";
import { ANALYSED_ROLES, ROLE_LABELS } from "@/lib/roles";
import { Alert, Badge, Button, Spinner } from "@/components/ui";

const cells = (n: number) => `${n.toLocaleString()} cell${n === 1 ? "" : "s"}`;

type Change = { kind: "renamed" | "typed" | "moved" | "tidied" | "left-out"; text: string; action?: "original" | "cells" | "include" };

const TYPE_WORD: Record<string, string> = { dates: "dates", numbers: "numbers", booleans: "yes/no values" };

// pamoq's reading of every column, what it changed, and the user's choice of what to analyse.
export function DatasetColumns({ ds, onRebuilt, onChanged, onShowCleaning }: {
  ds: Dataset; onRebuilt: () => void; onChanged: (d: Dataset) => void; onShowCleaning: (label: string) => void;
}) {
  const a = ds.analysis;
  const all = ds.columns.map((c) => c.name);
  const initial = useMemo(() => new Set(ds.analysis_columns ?? all), [ds.analysis_columns, all]);
  const [selected, setSelected] = useState<Set<string>>(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const changed = selected.size !== initial.size || [...selected].some((n) => !initial.has(n));
  const byName = useMemo(() => new Map((a?.columns ?? []).map((c) => [c.name, c])), [a]);

  // Everything pamoq did to each column: renames by the AI, types read by the cleaner, and choices
  // about what to analyse. Each with a way to undo or override it.
  const changes = useMemo(() => {
    const out = new Map<string, Change[]>();
    for (const c of ds.columns) {
      const r = byName.get(c.name);
      const list: Change[] = [];
      if (r && r.header !== undefined && r.header.trim() !== c.label.trim()) {
        list.push({ kind: "renamed", text: `Renamed from “${r.header || "(blank header)"}”`, action: "original" });
      }
      const rec = ds.cleaning?.columns.find((x) => x.label === c.label || (r && x.label === r.header));
      for (const st of rec?.steps ?? []) {
        if (TYPE_WORD[st.kind]) list.push({ kind: "typed", text: `Read as ${TYPE_WORD[st.kind]} (stored as text in the source) · ${cells(st.cells)}`, action: "cells" });
        else if (st.kind === "moved") list.push({ kind: "moved", text: `Misplaced values put back · ${cells(st.cells)}`, action: "cells" });
      }
      const tidied = (rec?.steps ?? []).filter((st) => ["trim", "placeholders", "spelling"].includes(st.kind)).reduce((n, st) => n + st.cells, 0);
      if (tidied) list.push({ kind: "tidied", text: `Spaces, placeholders or spelling tidied · ${cells(tidied)}`, action: "cells" });
      if (r && (r.relevance === "ignore" || !r.role || !ANALYSED_ROLES.includes(r.role)) && !selected.has(c.name)) {
        list.push({ kind: "left-out", text: `Left out of analysis${r.reason ? `: ${r.reason}` : ""}`, action: "include" });
      }
      if (list.length) out.set(c.name, list);
    }
    return out;
  }, [ds.columns, ds.cleaning, byName, selected]);
  const changeCount = [...changes.values()].reduce((n, l) => n + l.length, 0);

  function toggle(name: string, on: boolean) {
    setSelected((s) => { const n = new Set(s); if (on) n.add(name); else n.delete(name); return n; });
  }

  function suggest() {
    setSelected(new Set(ds.columns.filter((c) => {
      const r = byName.get(c.name);
      return r?.role && r.relevance !== "ignore" && ANALYSED_ROLES.includes(r.role);
    }).map((c) => c.name)));
  }

  async function rename(name: string, label: string) {
    const clean = label.trim();
    if (!clean) return;
    setError(null);
    try {
      onChanged(await api<Dataset>(`/datasets/${ds.id}/columns`, { method: "PATCH", body: JSON.stringify({ name, label: clean }) }));
      setEditing(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't rename the column");
    }
  }

  async function rebuild() {
    setBusy(true); setError(null);
    try {
      await api(`/datasets/${ds.id}/rebuild`, { method: "POST", body: JSON.stringify({ columns: [...selected] }) });
      onRebuilt();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't rebuild");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      {a?.summary && (
        <p className="flex items-start gap-2 text-sm">
          <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-accent" aria-hidden />
          <span><span className="font-medium">pamoq&apos;s reading:</span> {a.summary}</span>
        </p>
      )}
      {a?.source === "rules" && (
        <Alert tone="warn">The AI couldn&apos;t analyse these columns last time, so pamoq used its built-in rules. Rebuilding will try the AI again.</Alert>
      )}

      {changeCount > 0 && (
        <section aria-labelledby="col-changes" className="flex flex-col gap-3">
          <h3 id="col-changes" className="font-medium">What pamoq changed in your columns <span className="font-normal text-muted tabular-nums">· {changeCount}</span></h3>
          <ul className="flex flex-col divide-y divide-line rounded-2xl border border-line bg-surface">
            {ds.columns.filter((c) => changes.has(c.name)).map((c) => (
              <li key={c.name} className="flex flex-col gap-2 px-4 py-3 text-sm sm:flex-row sm:items-start sm:justify-between">
                <span className="flex w-40 shrink-0 flex-col gap-0.5">
                  <span className="font-medium">{c.label}</span>
                  {changes.get(c.name)!.some((ch) => ch.action === "cells") && (
                    <button type="button" onClick={() => onShowCleaning(byName.get(c.name)?.header || c.label)}
                      className="self-start text-xs font-medium text-accent hover:underline">See the cells</button>
                  )}
                </span>
                <ul className="flex min-w-0 flex-1 flex-col gap-1.5">
                  {changes.get(c.name)!.map((ch, i) => (
                    <li key={i} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                      <span className="text-muted">{ch.text}</span>
                      {ch.action === "original" && (
                        <button type="button" onClick={() => rename(c.name, byName.get(c.name)?.header || c.name)}
                          className="flex items-center gap-1 font-medium text-accent hover:underline">
                          <RotateCcw className="h-3.5 w-3.5" aria-hidden /> Use original name
                        </button>
                      )}
                      {ch.action === "include" && (
                        <button type="button" onClick={() => toggle(c.name, true)} className="font-medium text-accent hover:underline">Include</button>
                      )}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="overflow-x-auto rounded-2xl border border-line bg-surface">
        <table className="w-full border-collapse text-sm">
          <caption className="sr-only">Columns and whether each is used for analysis</caption>
          <thead>
            <tr className="border-b border-line text-left text-muted">
              <th scope="col" className="w-12 px-4 py-2.5 font-medium"><span className="sr-only">Use in analysis</span></th>
              <th scope="col" className="px-4 py-2.5 font-medium">Column</th>
              <th scope="col" className="px-4 py-2.5 font-medium">Holds</th>
              <th scope="col" className="hidden px-4 py-2.5 text-right font-medium sm:table-cell">Filled</th>
              <th scope="col" className="hidden px-4 py-2.5 font-medium md:table-cell">Why</th>
            </tr>
          </thead>
          <tbody>
            {ds.columns.map((c) => {
              const r = byName.get(c.name);
              const on = selected.has(c.name);
              return (
                <tr key={c.name} className={`border-b border-line last:border-0 ${on ? "" : "text-muted"}`}>
                  <td className="px-4 py-3">
                    <input type="checkbox" role="switch" checked={on} onChange={(e) => toggle(c.name, e.target.checked)}
                      aria-label={`Use ${c.label} in analysis`} className="h-4 w-4 accent-[var(--accent)]" />
                  </td>
                  <td className="px-4 py-3">
                    {editing === c.name ? (
                      <form className="flex items-center gap-1" onSubmit={(e) => { e.preventDefault(); rename(c.name, draft); }}>
                        <input autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={100} aria-label={`New name for ${c.label}`}
                          onKeyDown={(e) => { if (e.key === "Escape") setEditing(null); }}
                          className="w-40 rounded-md border border-line bg-background px-2 py-1 text-sm outline-none focus:border-accent" />
                        <button type="submit" aria-label="Save name" className="rounded-md p-1 text-accent hover:bg-background"><Check className="h-4 w-4" aria-hidden /></button>
                        <button type="button" onClick={() => setEditing(null)} aria-label="Cancel" className="rounded-md p-1 text-muted hover:bg-background"><X className="h-4 w-4" aria-hidden /></button>
                      </form>
                    ) : (
                      <span className="group flex items-center gap-1.5">
                        <span className="font-medium">{c.label}</span>
                        <button type="button" onClick={() => { setEditing(c.name); setDraft(c.label); }} aria-label={`Rename ${c.label}`}
                          className="rounded p-0.5 text-muted opacity-60 hover:text-foreground hover:opacity-100 focus-visible:opacity-100">
                          <Pencil className="h-3.5 w-3.5" aria-hidden />
                        </button>
                      </span>
                    )}
                    {r && r.header !== c.label && editing !== c.name && <span className="block text-xs text-muted">Header: {r.header || "(blank)"}</span>}
                  </td>
                  <td className="px-4 py-3">
                    {r?.role ? <Badge tone={r.relevance === "core" ? "accent" : "neutral"}>{ROLE_LABELS[r.role]}{r.relevance === "core" ? " · key" : ""}</Badge>
                      : <span className="text-muted">{on ? "Analysed on the next rebuild" : "Not used in analysis"}</span>}
                  </td>
                  <td className="hidden px-4 py-3 text-right tabular-nums sm:table-cell">{r ? `${r.filled_pct}%` : ""}</td>
                  <td className="hidden max-w-md px-4 py-3 text-muted md:table-cell">{r?.reason}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {error && <Alert>{error}</Alert>}
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={rebuild} disabled={busy || selected.size === 0}>
          {busy ? <Spinner /> : <RefreshCw className="h-4 w-4" aria-hidden />} Rebuild dashboard{changed ? " with these columns" : ""}
        </Button>
        {a && <Button variant="ghost" onClick={suggest}>Use pamoq&apos;s suggestions</Button>}
        <span className="text-sm text-muted" data-numeric>{selected.size} of {all.length} columns selected{changed ? " · rebuild to apply" : ""}</span>
      </div>
    </div>
  );
}
