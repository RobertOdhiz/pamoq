"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type Connection, type Dataset } from "@/lib/api";
import { OnboardingVisit } from "@/components/onboarding-visit";
import { PageHeader, Section } from "@/components/page-header";
import { useMe } from "@/components/session";
import { StatusBadge } from "@/components/status-badge";
import { ButtonLink, LoadingCards } from "@/components/ui";
import { Uploader } from "@/components/uploader";
import { ListTable } from "@/components/list-table";
import { ViewToggle, useListView } from "@/components/view-toggle";

function DatasetGrid({ datasets }: { datasets: Dataset[] }) {
  return (
    <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {datasets.map((d) => (
        <li key={d.id}>
          <Link href={`/app/datasets/${d.id}`}
            className="flex h-full flex-col gap-3 rounded-xl border border-line bg-surface p-4 transition hover:border-accent/60">
            <div className="flex items-start justify-between gap-3">
              <span className="font-medium">{d.name}</span>
              <StatusBadge status={d.status} />
            </div>
            <span className="text-sm text-muted">
              {d.row_count != null ? `${d.row_count.toLocaleString()} rows · ` : ""}{d.columns.length} columns
            </span>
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
    <Section title="Connections awaiting data">
      <ul aria-live="polite" className="divide-y divide-line rounded-xl border border-line bg-surface">
        {withoutData.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 p-3 text-sm">
            <Link href={`/app/connections#${c.id}`} className="font-medium text-accent hover:underline">{c.name}</Link>
            <span className="text-muted">{{ new: "Starting", queued: "Queued", syncing: "Fetching data", ok: "No data found", error: "Needs attention" }[c.status]}</span>
          </li>
        ))}
      </ul>
    </Section>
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

  const uploads = datasets.filter((d) => !d.connection_id);
  const linked = connections.filter((c) => datasets.some((d) => d.connection_id === c.id));
  const sourceOf = (d: Dataset) => connections.find((c) => c.id === d.connection_id);

  return (
    <div className="flex flex-col gap-10">
      <PageHeader
        title="Your data"
        description="Open a dataset to see its dashboard and ask questions about it."
        actions={<ViewToggle view={view} onChange={setView} label="Show datasets as" />}
      />

      {syncProgress}
      {view === "table" ? (
        <ListTable<Dataset>
          caption="Your datasets" rows={datasets} rowKey={(d) => d.id}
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
            { key: "status", label: "Status", sortValue: (d) => d.status, render: (d) => d.status === "ready" ? <span className="text-muted">Ready</span> : <StatusBadge status={d.status} /> },
          ]}
        />
      ) : <>
      {linked.map((c) => (
        <Section key={c.id} title={c.name}
          description={<>Synced automatically · {c.schedule_text}</>}
          actions={<Link href={`/app/connections#${c.id}`} className="text-sm font-medium text-accent hover:underline">Manage connection</Link>}>
          <DatasetGrid datasets={datasets.filter((d) => d.connection_id === c.id)} />
        </Section>
      ))}

      {uploads.length > 0 && (
        <Section title="Uploaded files" description="Files you added yourself. Upload a new version any time.">
          <DatasetGrid datasets={uploads} />
        </Section>
      )}
      </>}
    </div>
  );
}
