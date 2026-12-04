"use client";

import { Layers } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { Alert, Badge, Spinner } from "@/components/ui";

export type TabsSetting = { mode: "auto" | "pick" | "link"; gids: number[]; combine: boolean };
export const DEFAULT_TABS: TabsSetting = { mode: "auto", gids: [], combine: true };

type Tab = { gid: number; title: string; hidden: boolean; header: string[]; rows: number; more: boolean;
  columns: number; fill: number; relevant: boolean; reason: string; group: string | null };

// Which tabs of a spreadsheet to use. pamoq reads every tab and suggests the ones with real data;
// tabs with the same columns can become one dataset.
export function SheetTabsPicker({ url, account, value, onChange }: {
  url: string; account: string; value: TabsSetting; onChange: (v: TabsSetting) => void;
}) {
  const [tabs, setTabs] = useState<Tab[] | null>(null);
  const [title, setTitle] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ready = /docs\.google\.com\/spreadsheets\/d\//.test(url) && !!account && account !== "pending";

  useEffect(() => {
    if (!ready) return;
    let stop = false;
    const t = setTimeout(() => {
      setLoading(true); setError(null);
      api<{ title: string; tabs: Tab[] }>("/connections/sheet-tabs", {
        method: "POST", body: JSON.stringify({ kind: "google_sheets", values: { url, service_account: account } }),
      }).then((r) => { if (!stop) { setTabs(r.tabs); setTitle(r.title); } })
        .catch((e) => { if (!stop) { setTabs(null); setError(e instanceof Error ? e.message : "Couldn't read the tabs"); } })
        .finally(() => { if (!stop) setLoading(false); });
    }, 500);
    return () => { stop = true; clearTimeout(t); };
  }, [url, account, ready]);

  const groups = useMemo(() => {
    const m = new Map<string, string[]>();
    for (const t of tabs ?? []) if (t.group) m.set(t.group, [...(m.get(t.group) ?? []), t.title]);
    return m;
  }, [tabs]);
  const used = (t: Tab) => (value.mode === "auto" ? t.relevant : value.mode === "pick" ? value.gids.includes(t.gid) : false);

  if (!ready) {
    return (
      <p className="text-sm text-muted">
        {account === "" ? "With “Anyone with the link”, pamoq reads the tab in the link. To use several tabs, choose a service account."
          : "Paste the sheet link to see its tabs."}
      </p>
    );
  }

  return (
    <fieldset className="flex flex-col gap-3">
      <legend className="mb-1 flex items-center gap-2 text-sm font-medium"><Layers className="h-4 w-4 text-muted" aria-hidden /> Which tabs?{title && <span className="font-normal text-muted">in “{title}”</span>}</legend>
      <div role="radiogroup" aria-label="Which tabs" className="flex flex-col gap-1.5 text-sm">
        {([
          ["auto", "Tabs with data (recommended)", "pamoq checks again on every sync, so new tabs (next month's) join automatically."],
          ["pick", "Choose tabs", "Only the tabs you tick."],
          ["link", "Only the tab in the link", "One tab, like before."],
        ] as const).map(([m, label, hint]) => (
          <label key={m} className={`flex cursor-pointer items-start gap-2 rounded-lg border p-2.5 ${value.mode === m ? "border-accent bg-accent/5" : "border-line"}`}>
            <input type="radio" name="sheet-tabs-mode" className="mt-0.5 accent-[var(--accent)]" checked={value.mode === m}
              onChange={() => onChange({ ...value, mode: m, gids: m === "pick" && !value.gids.length ? (tabs ?? []).filter((t) => t.relevant).map((t) => t.gid) : value.gids })} />
            <span className="flex flex-col"><span className="font-medium">{label}</span><span className="text-xs text-muted">{hint}</span></span>
          </label>
        ))}
      </div>

      {loading && <span className="flex items-center gap-2 text-sm text-muted"><Spinner /> Reading the tabs…</span>}
      {error && <Alert>{error}</Alert>}
      {tabs && value.mode !== "link" && (
        <ul aria-label="Tabs in this spreadsheet" className="flex flex-col divide-y divide-line rounded-lg border border-line text-sm">
          {tabs.map((t) => (
            <li key={t.gid} className={`flex items-start gap-3 px-3 py-2 ${used(t) ? "" : "text-muted"}`}>
              <input type="checkbox" className="mt-1 accent-[var(--accent)]" checked={used(t)} disabled={value.mode === "auto"}
                aria-label={`Use the tab ${t.title}`}
                onChange={(e) => onChange({ ...value, gids: e.target.checked ? [...value.gids, t.gid] : value.gids.filter((g) => g !== t.gid) })} />
              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-foreground">{t.title}</span>
                  {t.hidden && <Badge>Hidden</Badge>}
                  {t.group && value.combine && (groups.get(t.group)?.length ?? 0) > 1 && <Badge tone="accent">Combined</Badge>}
                </span>
                <span className="text-xs tabular-nums">
                  {t.rows.toLocaleString()}{t.more ? "+" : ""} rows · {t.columns} columns · {t.relevant ? "Has data" : t.reason}
                </span>
                {t.header.length > 0 && <span className="truncate text-xs">Columns: {t.header.join(", ")}{t.columns > t.header.length ? "…" : ""}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
      {tabs && value.mode !== "link" && groups.size > 0 && (
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5 accent-[var(--accent)]" checked={value.combine} onChange={(e) => onChange({ ...value, combine: e.target.checked })} />
          <span>Combine tabs that have the same columns into one dataset
            <span className="block text-xs text-muted">{[...groups.values()].map((g) => g.join(", ")).join("; ")}. A “Sheet tab” column says which tab each row came from.</span>
          </span>
        </label>
      )}
    </fieldset>
  );
}
