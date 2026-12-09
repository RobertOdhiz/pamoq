"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, LayoutDashboard } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Alert, ButtonLink, LoadingCards } from "@/components/ui";
import { api, type Connection, type Dataset, type DatasetStatus } from "@/lib/api";
import { connectionDashboardPath, dashboardTableName, datasetDashboardPath, isBuilding, isSyncing } from "@/lib/dashboards";

type DashboardLink = { href: string; title: string; description: string; status: DatasetStatus };

function connectionLinks(connection: Connection): DashboardLink[] {
  const tables = connection.datasets;
  if (connection.dashboard_mode === "separate" && tables.length) {
    return tables.map((table) => ({
      href: datasetDashboardPath(table.id),
      title: dashboardTableName(table, connection),
      description: connection.name,
      status: table.status,
    }));
  }
  return [{
    href: connectionDashboardPath(connection.id),
    title: connection.name,
    description: `${tables.length} ${tables.length === 1 ? "table" : "tables"}`,
    status: connection.status === "error" || (!tables.some((table) => table.status === "ready") &&
      tables.some((table) => table.status === "error")) ? "error" :
      isSyncing(connection.status) || tables.some((table) => isBuilding(table.status)) ? "loading" : "ready",
  }];
}

export function DashboardsView() {
  const [links, setLinks] = useState<DashboardLink[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      let pending = false;
      try {
        const [connections, datasets] = await Promise.all([
          api<Connection[]>("/connections"), api<Dataset[]>("/datasets"),
        ]);
        if (stopped) return;
        const uploads = datasets.filter((data) => !data.connection_id);
        setLinks([
          ...connections.flatMap(connectionLinks),
          ...uploads.map((data) => ({
            href: datasetDashboardPath(data.id), title: data.name, description: "Uploaded file", status: data.status,
          })),
        ]);
        pending = connections.some((connection) => isSyncing(connection.status) ||
          connection.datasets.some((data) => isBuilding(data.status))) || uploads.some((data) => isBuilding(data.status));
        setError(null);
      } catch (err) {
        if (!stopped) setError(err instanceof Error ? err.message : "Could not load dashboards.");
      }
      if (!stopped) timer = setTimeout(load, pending ? 2500 : 12000);
    }
    void load();
    return () => { stopped = true; clearTimeout(timer); };
  }, []);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Dashboards" actions={<ButtonLink href="/app/new">Add data</ButtonLink>} />
      {error && <Alert>{error}</Alert>}
      {!links && !error && <LoadingCards count={3} label="Loading dashboards" />}
      {links?.length === 0 && <p className="rounded-xl border border-line bg-surface p-6 text-sm text-muted">Connect a source or upload a file to build a dashboard.</p>}
      {!!links?.length && (
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {links.map(({ href, title, description, status }) => (
            <li key={href}>
              <Link href={href} className="group flex h-full items-start gap-3 rounded-xl border border-line bg-surface p-4 hover:border-accent/60 focus-visible:outline-2 focus-visible:outline-accent">
                <LayoutDashboard className="mt-0.5 size-5 shrink-0 text-accent" aria-hidden />
                <span className="min-w-0 flex-1">
                  <span className="block break-words font-semibold group-hover:text-accent">{title}</span>
                  <span className="mt-1 block text-sm text-muted">{description}</span>
                </span>
                <StatusBadge status={status} />
                <ArrowUpRight className="mt-1 size-4 shrink-0 text-muted" aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
