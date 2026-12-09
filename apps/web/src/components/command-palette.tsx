"use client";

import { Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type Connection, type Dataset } from "@/lib/api";
import { DASHBOARDS_PATH } from "@/lib/dashboards";

type Item = { id: string; group: string; label: string; hint?: string; href?: string; run?: () => void };

const ACTIONS: Item[] = [
  { id: "a-upload", group: "Add data", label: "Upload a file", href: "/app/new?source=upload" },
  { id: "a-sheets", group: "Add data", label: "Connect Google Sheets", href: "/app/new?source=google_sheets" },
  { id: "a-url", group: "Add data", label: "Connect a JSON or CSV link", href: "/app/new?source=url" },
  { id: "a-api", group: "Add data", label: "Connect an API with several routes", href: "/app/new?source=api" },
  { id: "a-sample", group: "Add data", label: "Try sample data", href: "/app/new?source=sample" },
  { id: "p-data", group: "Go to", label: "Your data", href: "/app" },
  { id: "p-dashboards", group: "Go to", label: "Dashboards", href: DASHBOARDS_PATH },
  { id: "p-conn", group: "Go to", label: "Connections", href: "/app/connections" },
  { id: "p-compare", group: "Go to", label: "Compare datasets and ask across all your data", href: "/app/compare" },
  { id: "p-links", group: "Go to", label: "How your data connects (links)", href: "/app/compare#links" },
  { id: "h-start", group: "Help", label: "Help: getting started", href: "/docs" },
  { id: "h-sheets", group: "Help", label: "Help: connect Google Sheets (service accounts)", href: "/docs/google-sheets" },
  { id: "h-api", group: "Help", label: "Help: connect an API, routes and keys", href: "/docs/apis" },
  { id: "h-ask", group: "Help", label: "Help: dashboards and questions", href: "/docs/dashboards" },
  { id: "h-sql", group: "Help", label: "Help: write SQL, customise charts and layouts", href: "/docs/sql-and-layouts" },
  { id: "p-ws", group: "Settings", label: "Workspace name and time zone", href: "/app/settings#workspace" },
  { id: "p-google", group: "Settings", label: "Google access (service accounts)", href: "/app/settings#google" },
  { id: "p-sync", group: "Settings", label: "Sync schedules", href: "/app/settings#sync" },
  { id: "p-privacy", group: "Settings", label: "Privacy & data: export or delete", href: "/app/settings#privacy" },
];

const OPEN_EVENT = "pamoq:palette";
export const openPalette = () => window.dispatchEvent(new Event(OPEN_EVENT));

// Jump anywhere from the keyboard: ⌘K / Ctrl+K, or "/" when not typing.
export function CommandPalette() {
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [dynamic, setDynamic] = useState<Item[]>([]);

  const open = useCallback(() => {
    setQuery(""); setActive(0);
    dialog.current?.showModal();
    input.current?.focus();
    Promise.all([api<Dataset[]>("/datasets").catch(() => []), api<Connection[]>("/connections").catch(() => [])])
      .then(([ds, cs]) => setDynamic([
        ...ds.map((d) => ({ id: `d-${d.id}`, group: "Datasets", label: d.name, hint: `${d.row_count?.toLocaleString() ?? 0} rows`, href: `/app/datasets/${d.id}` })),
        ...cs.map((c) => ({ id: `c-${c.id}`, group: "Connections", label: c.name, hint: c.schedule_text, href: `/app/connections#${c.id}` })),
      ]));
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && (e.target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName));
      if ((e.key === "k" && (e.metaKey || e.ctrlKey)) || (e.key === "/" && !typing)) {
        e.preventDefault();
        open();
      }
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener(OPEN_EVENT, open);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener(OPEN_EVENT, open); };
  }, [open]);

  const items = useMemo(() => {
    const q = query.trim().toLowerCase();
    const all = [...dynamic.filter((d) => d.group === "Datasets"), ...ACTIONS, ...dynamic.filter((d) => d.group === "Connections")];
    return q ? all.filter((i) => `${i.label} ${i.group} ${i.hint ?? ""}`.toLowerCase().includes(q)) : all;
  }, [query, dynamic]);

  function go(item: Item | undefined) {
    if (!item) return;
    dialog.current?.close();
    if (item.href) router.push(item.href);
    item.run?.();
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(items.length - 1, a + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(0, a - 1)); }
    else if (e.key === "Enter") { e.preventDefault(); go(items[active]); }
  }

  useEffect(() => {
    document.getElementById(`cmd-${items[active]?.id}`)?.scrollIntoView({ block: "nearest" });
  }, [active, items]);

  let lastGroup = "";
  return (
    <dialog ref={dialog} aria-label="Search and jump to"
      className="m-auto mt-[12vh] w-[min(36rem,calc(100vw-2rem))] rounded-2xl border border-line bg-surface p-0 text-foreground backdrop:bg-black/50">
      <div className="flex items-center gap-3 border-b border-line px-4">
        <Search className="h-4 w-4 shrink-0 text-muted" aria-hidden />
        <input ref={input} value={query} onChange={(e) => { setQuery(e.target.value); setActive(0); }} onKeyDown={onKeyDown}
          placeholder="Search datasets, connections, settings…" aria-label="Search"
          role="combobox" aria-expanded aria-controls="cmd-list" aria-activedescendant={items[active] ? `cmd-${items[active].id}` : undefined}
          className="w-full bg-transparent py-4 text-base outline-none placeholder:text-muted" />
        <kbd className="hidden rounded border border-line px-1.5 py-0.5 text-xs text-muted sm:block">Esc</kbd>
      </div>
      <ul id="cmd-list" role="listbox" className="max-h-[50vh] overflow-y-auto p-2">
        {items.length === 0 && <li className="px-3 py-6 text-center text-sm text-muted">Nothing matches “{query}”.</li>}
        {items.map((item, i) => {
          const header = item.group !== lastGroup ? item.group : null;
          lastGroup = item.group;
          return (
            <li key={item.id} role="presentation">
              {header && <div className="px-3 pb-1 pt-3 text-xs font-medium uppercase tracking-wide text-muted">{header}</div>}
              <div id={`cmd-${item.id}`} role="option" aria-selected={i === active}
                onMouseMove={() => setActive(i)} onClick={() => go(item)}
                className={`flex cursor-pointer items-center justify-between gap-3 rounded-lg px-3 py-2 text-sm ${i === active ? "bg-accent/10 text-foreground" : ""}`}>
                <span className="truncate">{item.label}</span>
                {item.hint && <span className="shrink-0 text-xs text-muted">{item.hint}</span>}
              </div>
            </li>
          );
        })}
      </ul>
      <div className="flex gap-4 border-t border-line px-4 py-2 text-xs text-muted">
        <span>↑↓ to move</span><span>Enter to open</span><span>Esc to close</span>
      </div>
    </dialog>
  );
}
