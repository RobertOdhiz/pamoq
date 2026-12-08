"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, Database, Search, Sheet } from "lucide-react";
import { api, type Connection, type Dataset } from "@/lib/api";
import { OnboardingVisit } from "@/components/onboarding-visit";
import { PageHeader } from "@/components/page-header";
import { useMe } from "@/components/session";
import { StatusBadge } from "@/components/status-badge";
import { ButtonLink, LoadingCards } from "@/components/ui";
import { Uploader } from "@/components/uploader";
import { ListTable } from "@/components/list-table";
import { ViewToggle, useListView } from "@/components/view-toggle";

function DatasetGrid({ datasets, connections }: { datasets: Dataset[]; connections: Connection[] }) {
  return (
    <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {datasets.map((d) => (
        <li key={d.id}>
          <Link href={`/app/datasets/${d.id}`}
            className="group flex h-full flex-col gap-4 rounded-2xl border border-line bg-surface p-5 transition hover:border-accent/60 hover:shadow-sm focus-visible:outline-2 focus-visible:outline-accent">
            <div className="flex items-start justify-between gap-3 text-xs text-muted">
              <span className="flex min-w-0 items-center gap-2"><Database className="h-4 w-4 shrink-0" aria-hidden /><span className="truncate">{connections.find((c) => c.id === d.connection_id)?.name ?? "Uploaded file"}</span></span>
              <StatusBadge status={d.status} />
            </div>
            <div className="min-w-0 flex-1"><span className="block truncate text-base font-semibold group-hover:text-accent">{d.name}</span><span className="mt-1 block text-sm text-muted">{d.source === "live" ? "Live source" : d.source === "upload" ? "Uploaded data" : "Synced data"}</span></div>
            <div className="flex items-center justify-between gap-2 border-t border-line pt-3 text-xs text-muted"><span>{d.row_count != null ? `${d.row_count.toLocaleString()} rows` : "Rows pending"} · {d.columns.length} columns</span><ArrowUpRight className="h-4 w-4 group-hover:text-accent" aria-hidden /></div>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function WorkspaceHome() {
  const me = useMe();
  const [datasets, setDatasets] = useState<Dataset[] | null>(null);
  const [connections, setConnections] = useState<Connection[]>([]);
  const [view, setView] = useListView("datasets");
  const [query, setQuery] = useState("");
  const [source, setSource] = useState<"all" | "live" | "synced" | "upload">("all");
  const [status, setStatus] = useState<"all" | "ready" | "attention">("all");
  const withoutData = connections.filter((c) => !c.datasets.length);

  useEffect(() => {
    api<Dataset[]>("/datasets").then(setDatasets).catch(() => setDatasets([]));
    api<Connection[]>("/connections").then(setConnections).catch(() => {});
  }, []);

  const hasPending = withoutData.some((c) => ["new", "queued", "syncing"].includes(c.status));
  useEffect(() => {
    if (!hasPending) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      try {
        const [nextConnections, nextDatasets] = await Promise.all([
          api<Connection[]>("/connections"), api<Dataset[]>("/datasets"),
        ]);
        if (!cancelled) {
          setConnections(nextConnections);
          setDatasets(nextDatasets);
        }
      } catch {
        // Keep displaying the last known sync status.
      }
      if (!cancelled) timer = setTimeout(refresh, 2500);
    };
    timer = setTimeout(refresh, 2500);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [hasPending]);

  const syncProgress = withoutData.length > 0 && (
    <details className="rounded-xl border border-line bg-surface" open={hasPending}>
      <summary className="cursor-pointer px-4 py-3 text-sm font-semibold">Connections awaiting data · {withoutData.length}</summary>
      <ul aria-live="polite" className="divide-y divide-line rounded-xl border border-line bg-surface">
        {withoutData.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 p-3 text-sm">
            <Link href={`/app/connections#${c.id}`} className="font-medium text-accent hover:underline">{c.name}</Link>
            <span className="text-muted">{{ new: "Starting", queued: "Queued", syncing: "Fetching data", ok: "No data found", error: "Needs attention" }[c.status]}</span>
          </li>
        ))}
      </ul>
    </details>
  );

  if (datasets === null) {
    return (
      <div className="flex flex-col gap-10">
        <PageHeader title="Your data" description="Open a dataset to see its dashboard and ask questions about it." />
        <LoadingCards count={3} label="Loading your data" />
      </div>
    );
  }

  if (datasets.length === 0) {
    return (
      <div className="mx-auto flex w-full max-w-2xl flex-col gap-6 py-8">
        <PageHeader title={`Welcome, ${me.name.split(" ")[0]}`}
          description="Start with a spreadsheet: sales, expenses, survey answers, anything with rows and columns. pamoq turns it into a dashboard." />
        <OnboardingVisit />
        {syncProgress}
        <Uploader big />
        <div className="flex flex-wrap justify-center gap-3">
          {me.workspace_role === "owner" && <ButtonLink href="/app/new?source=google_sheets" variant="secondary">Connect a data source</ButtonLink>}
          <ButtonLink href="/demo" variant="secondary">Explore a sample dashboard</ButtonLink>
        </div>
      </div>
    );
  }

  const sourceOf = (d: Dataset) => connections.find((c) => c.id === d.connection_id);
  const filtered = datasets.filter((d) => {
    const nameMatches = `${d.name} ${sourceOf(d)?.name ?? "Uploaded file"}`.toLowerCase().includes(query.trim().toLowerCase());
    const sourceMatches = source === "all" || (source === "synced" ? d.source === "connector" : d.source === source);
    const statusMatches = status === "all" || (status === "ready" ? d.status === "ready" : d.status !== "ready");
    return nameMatches && sourceMatches && statusMatches;
  });
  const attentionCount = datasets.filter((d) => d.status !== "ready").length;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Your data"
        description="Find a table, inspect its rows, or open its dashboard."
        actions={<ButtonLink href="/app/new">Add data</ButtonLink>}
      />

      {syncProgress}
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-xl border border-line bg-surface p-4"><p className="text-xs text-muted">Datasets</p><p className="mt-1 text-2xl font-semibold tabular-nums">{datasets.length}</p></div>
        <div className="rounded-xl border border-line bg-surface p-4"><p className="text-xs text-muted">Live sources</p><p className="mt-1 text-2xl font-semibold tabular-nums">{datasets.filter((d) => d.source === "live").length}</p></div>
        <div className={`rounded-xl border p-4 ${attentionCount ? "border-warn/40 bg-warn/5" : "border-line bg-surface"}`}><p className="text-xs text-muted">Preparing or needs attention</p><p className="mt-1 text-2xl font-semibold tabular-nums">{attentionCount}</p></div>
      </div>
      <section aria-label="Find datasets" className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-4">
        <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-base font-semibold">Browse datasets <span className="font-normal text-muted">· {filtered.length}</span></h2><ViewToggle view={view} onChange={setView} label="Show datasets as" /></div>
        <div className="flex flex-wrap gap-2">
          <label className="relative min-w-52 flex-1"><Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden /><span className="sr-only">Search datasets</span><input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search datasets or sources" className="w-full rounded-lg border border-line bg-background py-2 pl-9 pr-3 text-sm" /></label>
          <label className="sr-only" htmlFor="dataset-source">Filter by source</label><select id="dataset-source" value={source} onChange={(e) => setSource(e.target.value as typeof source)} className="rounded-lg border border-line bg-background px-3 py-2 text-sm"><option value="all">All sources</option><option value="live">Live databases</option><option value="synced">Synced data</option><option value="upload">Uploads</option></select>
          <label className="sr-only" htmlFor="dataset-status">Filter by status</label><select id="dataset-status" value={status} onChange={(e) => setStatus(e.target.value as typeof status)} className="rounded-lg border border-line bg-background px-3 py-2 text-sm"><option value="all">All statuses</option><option value="ready">Ready</option><option value="attention">Preparing or needs attention</option></select>
        </div>
      </section>
      {filtered.length === 0 && <div className="rounded-xl border border-dashed border-line p-8 text-center"><Sheet className="mx-auto h-6 w-6 text-muted" aria-hidden /><p className="mt-2 font-medium">No datasets match these filters</p><button type="button" onClick={() => { setQuery(""); setSource("all"); setStatus("all"); }} className="mt-2 text-sm font-medium text-accent hover:underline">Clear filters</button></div>}
      {filtered.length > 0 && (view === "table" ? (
        <ListTable<Dataset>
          caption="Your datasets" rows={filtered} rowKey={(d) => d.id}
          initialSort={{ key: "updated", dir: "desc" }}
          columns={[
            { key: "name", label: "Name", sortValue: (d) => d.name.toLowerCase(), render: (d) => (
              <Link href={`/app/datasets/${d.id}`} className="font-medium hover:text-accent hover:underline">{d.name}</Link>) },
            { key: "source", label: "Source", sortValue: (d) => sourceOf(d)?.name ?? "Uploaded file", render: (d) => {
              const c = sourceOf(d);
              return c ? <Link href={`/app/connections#${c.id}`} className="text-muted hover:text-foreground hover:underline">{c.name}</Link>
                : <span className="text-muted">Uploaded file</span>;
            } },
            { key: "rows", label: "Rows", numeric: true, sortValue: (d) => d.row_count, render: (d) => d.row_count?.toLocaleString() ?? "" },
            { key: "columns", label: "Columns", numeric: true, hideBelow: "sm", sortValue: (d) => d.columns.length, render: (d) => d.columns.length },
            { key: "updated", label: "Updated", hideBelow: "md", sortValue: (d) => d.updated_at, render: (d) => (
              <span className="text-muted">{new Date(d.updated_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</span>) },
            { key: "status", label: "Status", sortValue: (d) => d.status, render: (d) => <StatusBadge status={d.status} /> },
          ]}
        />
      ) : <DatasetGrid datasets={filtered} connections={connections} />)}
    </div>
  );
}
