"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { AskPanel } from "@/components/ask-panel";
import { DatasetDashboard } from "@/components/dataset-dashboard";
import { PageHeader, Section } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Alert, Button, LoadingCards, Skeleton, Spinner } from "@/components/ui";
import { useMe } from "@/components/session";
import { api, type Connection, type ConnectionDataset } from "@/lib/api";
import { DASHBOARDS_PATH, dashboardTableName, datasetDashboardPath, isBuilding, isSyncing } from "@/lib/dashboards";

const crumbs = [{ href: DASHBOARDS_PATH, label: "Dashboards" }];
const linkStyle = "text-sm font-medium text-accent hover:underline";

export function ConnectionDashboardView() {
  const { id } = useParams<{ id: string }>();
  return <ConnectionDashboard key={id} id={id} />;
}

function ConnectionDashboard({ id }: { id: string }) {
  const owner = useMe().workspace_role === "owner";
  const [connection, setConnection] = useState<Connection | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [reload, setReload] = useState(0);
  const [askDatasetId, setAskDatasetId] = useState<string | null>(null);
  const [chartVersions, setChartVersions] = useState<Record<string, number>>({});
  const syncing = connection && isSyncing(connection.status);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      let pending = false;
      try {
        const next = await api<Connection>(`/connections/${id}`);
        if (stopped) return;
        setConnection(next);
        setError(null);
        pending = isSyncing(next.status) || next.datasets.some((data) => isBuilding(data.status) || data.improving);
      } catch (err) {
        if (!stopped) setError(err instanceof Error ? err.message : "Could not load this dashboard.");
      }
      if (!stopped) timer = setTimeout(load, pending ? 2000 : 12000);
    }
    void load();
    return () => { stopped = true; clearTimeout(timer); };
  }, [id, reload]);

  async function syncNow() {
    setStarting(true);
    setActionError(null);
    try {
      await api(`/connections/${id}/sync`, { method: "POST" });
      setConnection((current) => current && { ...current, status: "queued" });
      setReload((value) => value + 1);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not start a sync.");
    } finally {
      setStarting(false);
    }
  }

  async function rebuild(datasetId: string) {
    setActionError(null);
    try {
      await api(`/datasets/${datasetId}/rebuild`, { method: "POST" });
      setReload((value) => value + 1);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not rebuild these charts.");
    }
  }

  if (!connection) return (
    <div className="flex flex-col gap-6">
      <PageHeader crumbs={crumbs} title="Dashboard" />
      {error ? <Alert>{error}</Alert> : <LoadingCards count={3} label="Loading dashboard" />}
    </div>
  );

  const tables = connection.datasets;
  const separate = connection.dashboard_mode === "separate";
  const readyTables = tables.filter((data) => data.status === "ready");
  const askDataset = readyTables.find((data) => data.id === askDatasetId) ?? readyTables[0];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader crumbs={crumbs} title={connection.name}
        description={`${tables.length} ${tables.length === 1 ? "table" : "tables"}`}
        actions={<>
          <Link href={`/app/connections#${id}`} className={linkStyle}>View connection</Link>
          {owner && <Button variant="secondary" onClick={syncNow} disabled={starting || !!syncing}>
            {(starting || syncing) && <Spinner />} {syncing ? "Syncing…" : "Sync now"}
          </Button>}
        </>} />
      {error && <Alert>{error}</Alert>}
      {actionError && <Alert>{actionError}</Alert>}
      {connection.status === "error" && <Alert>{connection.detail ?? "The last sync failed."}</Alert>}
      {!separate && askDataset && (
        <AskPanel key={askDataset.id} floating datasetId={askDataset.id} table={askDataset.table_name}
          starters={askDataset.row_count ? ["How many rows are in this dataset?"] : []}
          onPinned={() => setChartVersions((versions) => ({ ...versions, [askDataset.id]: (versions[askDataset.id] ?? 0) + 1 }))}
          scope={readyTables.length > 1 && (
            <label className="flex min-w-0 max-w-full items-center gap-2 text-sm font-medium">
              Table
              <select value={askDataset.id} onChange={(event) => setAskDatasetId(event.target.value)}
                className="min-w-0 truncate rounded-lg border border-line bg-surface py-1.5 pl-2 text-sm">
                {readyTables.map((data) => <option key={data.id} value={data.id}>{dashboardTableName(data, connection)}</option>)}
              </select>
            </label>
          )} />
      )}
      {tables.length === 0 && (
        <p role="status" className="flex items-center gap-2 rounded-xl border border-line bg-surface p-4 text-sm text-muted">
          {syncing ? <><Spinner /> {connection.status === "queued" ? "Waiting to sync…" : "Waiting for the first tables…"}</>
            : "This connection has no tables to display yet."}
        </p>
      )}
      {tables.length > 1 && (
        <nav aria-label={separate ? "Table dashboards" : "Tables on this dashboard"}>
          <ul className="flex flex-wrap gap-2">
            {tables.map((data) => (
              <li key={data.id}><Link href={separate ? datasetDashboardPath(data.id) : `#table-${data.id}`}
                className="inline-block max-w-full break-all rounded-lg border border-line bg-surface px-3 py-1.5 text-sm hover:border-accent hover:text-accent">{dashboardTableName(data, connection)}</Link></li>
            ))}
          </ul>
        </nav>
      )}
      {separate && tables.length === 1 && <Link href={datasetDashboardPath(tables[0].id)} className={linkStyle}>{tables[0].name}</Link>}
      {!separate && tables.map((data) => (
        <Section key={data.id} id={`table-${data.id}`} title={dashboardTableName(data, connection)}
          actions={<><StatusBadge status={data.status} /><Link href={`/app/datasets/${data.id}`} className={linkStyle}>View data</Link></>}>
          {data.status === "error" && <Alert>{data.detail ?? "Could not prepare this table."}</Alert>}
          {isBuilding(data.status) && <p role="status" className="flex items-center gap-2 text-sm text-muted"><Spinner /> {data.detail ?? "Preparing charts…"}</p>}
          {data.status === "ready" && <TableCharts data={data}
            version={`${connection.last_sync_at ?? ""}-${chartVersions[data.id] ?? 0}`} onRebuild={() => rebuild(data.id)} />}
        </Section>
      ))}
    </div>
  );
}

function TableCharts({ data, version, onRebuild }: {
  data: ConnectionDataset; version: string; onRebuild: () => void;
}) {
  const container = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setVisible(true);
        observer.disconnect();
      }
    }, { rootMargin: "250px" });
    if (container.current) observer.observe(container.current);
    return () => observer.disconnect();
  }, []);
  return (
    <div ref={container} className="flex flex-col gap-3">
      {visible ? <DatasetDashboard data={data} version={version} onRebuild={onRebuild} showQuestions={false} />
        : <Skeleton className="h-56 rounded-2xl" />}
    </div>
  );
}
