"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, Fragment } from "react";
import { ArrowRight, Clock3, Database, Search } from "lucide-react";
import { api, type Connection, type ConnectorInfo, type Schedule, type Workspace } from "@/lib/api";
import { formatWhen } from "@/lib/format";
import { connectionDashboardPath, datasetDashboardPath } from "@/lib/dashboards";
import { useMe } from "@/components/session";
import { PageHeader } from "@/components/page-header";
import { ScheduleEditor } from "@/components/schedule-editor";
import { ListTable } from "@/components/list-table";
import { StatusBadge } from "@/components/status-badge";
import { ViewToggle, useListView } from "@/components/view-toggle";
import { Alert, Button, ButtonLink, LoadingCards, Spinner } from "@/components/ui";

const STATUS: Record<Connection["status"], [string, string]> = {
  new: ["Starting", "bg-warn/10 text-warn"],
  queued: ["Queued", "bg-warn/10 text-warn"],
  syncing: ["Syncing", "bg-warn/10 text-warn"],
  ok: ["Up to date", "bg-ok/10 text-ok"],
  error: ["Needs attention", "bg-bad/10 text-bad"],
};

function ConnectionStatus({ c }: { c: Connection }) {
  const [label, cls] = STATUS[c.status];
  const working = ["new", "queued", "syncing"].includes(c.status);
  const text = c.status === "queued" && c.queue_position
    ? `Queued · ${c.queue_position === 1 ? "next" : `#${c.queue_position} in line`}` : label;
  return (
    <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${cls}`}>
      {working && <Spinner className="h-3 w-3" />}{text}
    </span>
  );
}

export function ago(iso: string | null): string {
  if (!iso) return "never";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

export function ConnectionsView() {
  const owner = useMe().workspace_role === "owner";
  const router = useRouter();
  const [catalog, setCatalog] = useState<ConnectorInfo[]>([]);
  const [connections, setConnections] = useState<Connection[] | null>(null);
  const [tz, setTz] = useState("UTC");
  const [focus, setFocus] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [view, setView] = useListView("connections");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<"all" | "active" | "attention">("all");
  const [actionError, setActionError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const load = useCallback(() => api<Connection[]>("/connections").then((items) => { setConnections(items); setLoadError(null); }).catch((e) => setLoadError(e instanceof Error ? e.message : "Could not load connections")), []);

  useEffect(() => {
    api<ConnectorInfo[]>("/connectors").then(setCatalog).catch(() => {});
    api<Workspace>("/workspace").then((w) => setTz(w.timezone)).catch(() => {});
    load();
    // Links like /app/connections#<id> jump straight to that connection with its schedule open
    const read = () => {
      const hash = window.location.hash.slice(1);
      if (hash === "add") router.replace("/app/new?source=google_sheets");  // old links
      else {
        setFocus(hash || null);
        if (hash) setSelectedId(hash);
        if (hash) setView("cards");
      }
    };
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, [load, router, setView]);

  const busy = connections?.some((c) => ["new", "queued", "syncing"].includes(c.status) ||
    c.datasets.some((d) => d.status !== "ready" && d.status !== "error"));
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(load, 2500);
    return () => clearInterval(t);
  }, [busy, load]);

  const filtered = (connections ?? []).filter((c) => {
    const matches = `${c.name} ${c.kind} ${c.datasets.map((d) => d.name).join(" ")}`.toLowerCase().includes(query.trim().toLowerCase());
    const state = filter === "all" || (filter === "attention" ? c.status === "error" : ["new", "queued", "syncing"].includes(c.status));
    return matches && state;
  });
  const activeCount = connections?.filter((c) => ["new", "queued", "syncing"].includes(c.status)).length ?? 0;
  const errorCount = connections?.filter((c) => c.status === "error").length ?? 0;
  const selected = filtered.find((c) => c.id === selectedId) ?? filtered[0];

  function selectConnection(id: string) {
    setSelectedId(id);
    setFocus(null);
    window.history.replaceState(null, "", `/app/connections#${id}`);
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Connections"
        description="Monitor your sources, sync data, and manage schedules."
        actions={owner && <ButtonLink href="/app/new?source=google_sheets">Add connection</ButtonLink>}
      />
      {actionError && <Alert>{actionError}</Alert>}
      {loadError && <Alert>{loadError}</Alert>}

      {!!connections?.length && <div className="flex flex-col gap-3"><div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted"><span><strong className="font-semibold text-foreground">{connections.length}</strong> sources</span><span><strong className={activeCount ? "font-semibold text-warn" : "font-semibold text-foreground"}>{activeCount}</strong> syncing or queued</span><span><strong className={errorCount ? "font-semibold text-bad" : "font-semibold text-foreground"}>{errorCount}</strong> need attention</span></div><div className="flex flex-wrap items-center gap-2 rounded-2xl border border-line bg-surface p-3"><label className="relative min-w-48 flex-1"><Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden /><span className="sr-only">Search connections</span><input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search sources or tables" className="w-full rounded-lg border border-line bg-background py-2 pl-9 pr-3 text-sm" /></label><label htmlFor="connection-filter" className="sr-only">Filter connections</label><select id="connection-filter" value={filter} onChange={(e) => setFilter(e.target.value as typeof filter)} className="rounded-lg border border-line bg-background px-3 py-2 text-sm"><option value="all">All statuses</option><option value="active">Syncing or queued</option><option value="attention">Needs attention</option></select><ViewToggle view={view} onChange={setView} label="Show connections as" /></div></div>}

      {connections === null ? (loadError ? <Button variant="secondary" onClick={() => void load()}>Try loading again</Button> : <LoadingCards count={2} label="Loading connections" />) : connections.length === 0 ? (
        owner ? <section aria-labelledby="first-title" className="flex flex-col gap-4">
          <h2 id="first-title" className="font-medium">Connect your first tool</h2>
          <ul className="grid gap-3 sm:grid-cols-2">
            {catalog.map((c) => (
              <li key={c.kind}>
                <Link href={`/app/new?source=${c.kind}`}
                  className="flex h-full flex-col gap-1 rounded-xl border border-line bg-surface p-5 transition hover:border-accent/60">
                  <span className="font-medium">{c.title}</span>
                  <span className="text-sm text-muted">{c.description}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section> : <p className="text-sm text-muted">No tools are connected to this workspace.</p>
      ) : filtered.length === 0 ? <div className="rounded-xl border border-dashed border-line p-8 text-center"><p className="font-medium">No connections match these filters</p><button type="button" onClick={() => { setQuery(""); setFilter("all"); }} className="mt-2 text-sm font-medium text-accent hover:underline">Clear filters</button></div> : view === "table" ? (
        <ListTable<Connection>
          caption="Your connections" rows={filtered} rowKey={(c) => c.id}
          columns={[
            { key: "name", label: "Name", sortValue: (c) => c.name.toLowerCase(), render: (c) => {
              const others = c.datasets.filter((d) => d.name !== c.name);
              return (
                <span className="flex flex-col">
                  {c.datasets.length === 1 && !others.length
                    ? <Link href={`/app/datasets/${c.datasets[0].id}`} className="font-medium hover:text-accent hover:underline">{c.name}</Link>
                    : <span className="font-medium">{c.name}</span>}
                  <span className="text-xs text-muted">
                    {catalog.find((k) => k.kind === c.kind)?.title ?? c.kind}
                    {others.map((d) => <Fragment key={d.id}> · <Link href={`/app/datasets/${d.id}`} className="hover:text-accent hover:underline">{d.name}</Link></Fragment>)}
                  </span>
                </span>
              );
            } },
            { key: "schedule", label: "Schedule", hideBelow: "lg", sortValue: (c) => c.schedule_text, render: (c) => <span className="text-muted">{c.schedule_text}</span> },
            { key: "next", label: "Next sync", hideBelow: "sm", nowrap: true, sortValue: (c) => c.next_sync_at, render: (c) => (
              <span className="tabular-nums text-muted">{c.next_sync_at ? formatWhen(c.next_sync_at, tz) : "Manual"}</span>) },
            { key: "status", label: "Status", nowrap: true, sortValue: (c) => c.status, render: (c) => c.status === "ok"
              ? <span className="text-muted">Synced {ago(c.last_sync_at)}</span> : <ConnectionStatus c={c} /> },
            { key: "actions", label: "Actions", nowrap: true, align: "right", render: (c) => (
              <span className="flex justify-end gap-1">
                {owner && <Button variant="secondary" className="px-3 py-1.5 text-xs" disabled={["new", "queued", "syncing"].includes(c.status)}
                  onClick={() => { setActionError(null); void api(`/connections/${c.id}/sync`, { method: "POST" }).then(load).catch((e) => setActionError(e instanceof Error ? e.message : "Could not start sync")); }}>Sync now</Button>}
                <Button variant="ghost" className="px-3 py-1.5 text-xs"
                  onClick={() => { setView("cards"); selectConnection(c.id); }}>Details</Button>
              </span>) },
          ]}
        />
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(16rem,0.8fr)_minmax(0,1.7fr)]">
          <nav aria-label="Choose a connection" className="max-h-[70vh] overflow-y-auto rounded-2xl border border-line bg-surface p-2">
            {filtered.map((c) => <button key={c.id} type="button" onClick={() => selectConnection(c.id)} aria-current={selected?.id === c.id ? "true" : undefined}
              className={`flex w-full items-center justify-between gap-3 rounded-xl p-3 text-left transition ${selected?.id === c.id ? "bg-accent/10 ring-1 ring-accent/20" : "hover:bg-background"}`}>
              <span className="min-w-0"><span className="block truncate text-sm font-semibold">{c.name}</span><span className="mt-1 block text-xs text-muted">{catalog.find((k) => k.kind === c.kind)?.title ?? c.kind} · {c.datasets.length} {c.datasets.length === 1 ? "table" : "tables"}</span></span><span className="flex shrink-0 items-center gap-2">{c.status === "error" ? <span className="size-2 rounded-full bg-bad" aria-label="Needs attention" /> : c.status === "ok" ? <span className="size-2 rounded-full bg-ok" aria-label="Up to date" /> : <span className="size-2 animate-pulse rounded-full bg-warn" aria-label="Syncing" />}<ArrowRight className="h-4 w-4 text-muted" aria-hidden /></span>
            </button>)}
          </nav>
          {selected && <ConnectionCard key={selected.id} c={selected} tz={tz} focused={owner && focus === selected.id} owner={owner}
            title={catalog.find((k) => k.kind === selected.kind)?.title ?? selected.kind} onChange={load} />}
        </div>
      )}
    </div>
  );
}

function ConnectionCard({ c, title, tz, focused, owner, onChange }:
  { c: Connection; title: string; tz: string; focused: boolean; owner: boolean; onChange: () => Promise<void> }) {
  const [panel, setPanel] = useState<null | "schedule" | "remove">(focused ? "schedule" : null);
  const [draft, setDraft] = useState<Schedule>(c.schedule);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savingLayout, setSavingLayout] = useState(false);
  const working = ["new", "queued", "syncing"].includes(c.status);
  const separate = c.dashboard_mode === "separate";

  useEffect(() => {
    if (focused) document.getElementById(c.id)?.scrollIntoView({ block: "start" });
  }, [focused, c.id]);

  async function act(fn: () => Promise<unknown>): Promise<boolean> {
    setError(null);
    try { await fn(); await onChange(); return true; } catch (e) { setError(e instanceof Error ? e.message : "Something went wrong"); return false; }
  }

  async function saveSchedule() {
    setSaving(true);
    const saved = await act(() => api(`/connections/${c.id}`, { method: "PATCH", body: JSON.stringify({ schedule: draft }) }));
    setSaving(false);
    if (saved) setPanel(null);
  }

  async function changeDashboardLayout() {
    setSavingLayout(true);
    await act(() => api(`/connections/${c.id}`, {
      method: "PATCH", body: JSON.stringify({ dashboard_mode: separate ? "grouped" : "separate" }),
    }));
    setSavingLayout(false);
  }

  return (
    <section id={c.id} aria-label={`${c.name} details`} className={`flex min-w-0 scroll-mt-24 flex-col gap-5 rounded-2xl border bg-surface p-4 sm:p-6 ${focused ? "border-accent" : "border-line"}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wide text-muted">{title}</p>
          <h2 className="mt-1 break-words text-xl font-semibold">{c.name}</h2>
        </div>
        <ConnectionStatus c={c} />
      </div>
      <div className="flex flex-wrap gap-2">
        {!separate && <ButtonLink href={connectionDashboardPath(c.id)} variant="secondary">Open dashboard</ButtonLink>}
        {owner && (separate || c.datasets.length > 1) &&
          <Button variant="ghost" disabled={savingLayout} onClick={changeDashboardLayout}>
            {savingLayout && <Spinner />} {separate ? "Use one dashboard" : "Use separate dashboards"}
          </Button>}
      </div>

      {c.status === "error" && c.detail && <Alert>{c.detail}</Alert>}

      <dl className="grid gap-3 rounded-xl bg-background p-4 text-sm sm:grid-cols-3"><div><dt className="flex items-center gap-1.5 text-xs text-muted"><Database className="h-3.5 w-3.5" aria-hidden />Tables</dt><dd className="mt-1 font-semibold tabular-nums">{c.datasets.length}</dd></div><div><dt className="flex items-center gap-1.5 text-xs text-muted"><Clock3 className="h-3.5 w-3.5" aria-hidden />Last sync</dt><dd className="mt-1 font-medium">{ago(c.last_sync_at)}</dd></div><div><dt className="text-xs text-muted">Next sync</dt><dd className="mt-1 font-medium">{c.next_sync_at ? formatWhen(c.next_sync_at, tz) : "Manual"}</dd></div></dl>
      {(c.database_text || c.request_text || c.secret_hint || c.config.service_account) && <details className="rounded-xl border border-line px-3 py-2 text-sm"><summary className="cursor-pointer font-medium">Connection details</summary><p className="mt-2 break-words text-xs text-muted">{c.database_text || c.request_text || (c.secret_hint ? `Key ${c.secret_hint}` : "")}{c.config.service_account ? " · Private service account" : ""}</p></details>}

      {c.datasets.length > 0 && (
        <div className="flex flex-col gap-2"><h3 className="text-sm font-semibold">Tables from this source</h3>
          <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line" aria-label="Datasets from this connection">
            {c.datasets.map((d) => (
              <li key={d.id}>
                <Link href={`/app/datasets/${d.id}`}
                  className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 text-sm hover:bg-background hover:text-accent">
                  <span className="min-w-0 truncate font-medium">{d.name}</span>
                  <span className="text-xs text-muted">{d.row_count != null ? `${d.row_count.toLocaleString()} rows` : "Rows pending"}</span>
                  {d.status !== "ready" && <StatusBadge status={d.status} />}
                </Link>
                {separate && <Link href={datasetDashboardPath(d.id)}
                  className="inline-block px-3 pb-2.5 text-sm font-medium text-accent hover:underline">Open dashboard<span className="sr-only"> for {d.name}</span></Link>}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-line pt-3 text-sm">
        <span className="text-muted">Schedule: <span className="font-medium text-foreground">{c.schedule_text}</span></span>
        {owner && <div className="ml-auto flex flex-wrap items-center gap-1">
          <Button variant="secondary" disabled={working} onClick={() => act(() => api(`/connections/${c.id}/sync`, { method: "POST" }))}>
            Sync now
          </Button>
          <Button variant="ghost" aria-expanded={panel === "schedule"} onClick={() => { setDraft(c.schedule); setPanel(panel === "schedule" ? null : "schedule"); }}>
            Schedule
          </Button>
          <Button variant="ghost" onClick={() => setPanel(panel === "remove" ? null : "remove")} disabled={working}>Remove</Button>
        </div>}
      </div>

      {owner && panel === "schedule" && (
        <div className="flex flex-col gap-3 rounded-lg bg-background p-4">
          <ScheduleEditor value={draft} onChange={setDraft} timezone={tz}
            minutes={c.kind === "database" && (c.config.mode === "replica" || c.config.mode === "copy")} />
          <div className="flex gap-2">
            <Button onClick={saveSchedule} disabled={saving || JSON.stringify(draft) === JSON.stringify(c.schedule)}>
              {saving && <Spinner />} Save schedule
            </Button>
            <Button variant="ghost" onClick={() => setPanel(null)}>Close</Button>
          </div>
        </div>
      )}
      {owner && panel === "remove" && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-bad/30 p-3 text-sm">
          <span>Remove <strong>{c.name}</strong>? Its stored key, synced tables and their dashboards will be deleted.</span>
          <span className="ml-auto flex gap-2">
            <Button variant="secondary" className="text-bad" onClick={() => act(() => api(`/connections/${c.id}`, { method: "DELETE" }))}>Remove</Button>
            <Button variant="ghost" onClick={() => setPanel(null)}>Keep it</Button>
          </span>
        </div>
      )}
      {error && <Alert>{error}</Alert>}
    </section>
  );
}
