"use client";

import Link from "next/link";
import { useMe } from "@/components/session";

import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, type Connection, type Dataset, type DatasetStatus } from "@/lib/api";
import { CleaningRecord } from "@/components/cleaning-record";
import { DatasetDashboard } from "@/components/dataset-dashboard";
import { DataPreview } from "@/components/data-preview";
import { DatasetColumns } from "@/components/dataset-columns";
import { PageHeader } from "@/components/page-header";
import { Check } from "lucide-react";
import { Alert, Button, Skeleton, Spinner } from "@/components/ui";
import { ago } from "@/components/views/connections-view";
import { connectionDashboardPath, DASHBOARDS_PATH } from "@/lib/dashboards";

const TABS = [
  { id: "dashboard" as const, label: "Dashboard" },
  { id: "data" as const, label: "Data" },
  { id: "columns" as const, label: "Columns" },
  { id: "cleaning" as const, label: "What was cleaned" },
];

const STEPS: { status: DatasetStatus; label: string }[] = [
  { status: "loading", label: "Saving your data" },
  { status: "analysing", label: "Analysing your columns" },
  { status: "building", label: "Building your dashboard" },
];

export function DatasetView({ dashboardPage = false }: { dashboardPage?: boolean }) {
  const { id } = useParams<{ id: string }>();
  return <DatasetDetails key={id} id={id} dashboardPage={dashboardPage} />;
}

function DatasetDetails({ id, dashboardPage }: { id: string; dashboardPage: boolean }) {
  const owner = useMe().workspace_role === "owner";
  const router = useRouter();
  const [ds, setDs] = useState<Dataset | null>(null);
  const [conn, setConn] = useState<Connection | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [dashVersion, setDashVersion] = useState(0);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [selectedTab, setTab] = useState<"dashboard" | "data" | "columns" | "cleaning">("dashboard");
  const [reload, setReload] = useState(0);
  const [cleaningFocus, setCleaningFocus] = useState<string | null>(null);

  const loadConn = useCallback((cid: string) => api<Connection>(`/connections/${cid}`).then(setConn).catch(() => {}), []);

  // Poll while the dataset is being prepared
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let stop = false;
    const load = async () => {
      try {
        const d = await api<Dataset>(`/datasets/${id}`);
        if (stop) return;
        setDs(d);
        if (d.connection_id) loadConn(d.connection_id);
        if (d.status !== "ready" && d.status !== "error") timer = setTimeout(load, 1500);
        else if (d.improving) timer = setTimeout(load, 3000);   // the AI's version replaces it when ready
      } catch (e) {
        if (!stop) setError(e instanceof Error ? e.message : "Could not load this dataset");
      }
    };
    load();
    return () => { stop = true; clearTimeout(timer); };
  }, [id, loadConn, reload]);

  // While its connection syncs, keep checking; refresh numbers and dashboard when it finishes
  const syncing = conn && ["new", "queued", "syncing"].includes(conn.status);
  useEffect(() => {
    if (!syncing || !conn) return;
    const t = setInterval(async () => {
      const c = await api<Connection>(`/connections/${conn.id}`).catch(() => null);
      if (!c) return;
      setConn(c);
      if (!["new", "queued", "syncing"].includes(c.status)) {
        api<Dataset>(`/datasets/${id}`).then(setDs).catch(() => {});
        setDashVersion((v) => v + 1);
      }
    }, 2500);
    return () => clearInterval(t);
  }, [syncing, conn, id]);

  async function rebuildNow() {
    setActionError(null);
    try {
      await api(`/datasets/${id}/rebuild`, { method: "POST" });
      setReload((k) => k + 1);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Couldn't rebuild");
    }
  }

  async function syncNow() {
    if (!conn) return;
    setActionError(null);
    try {
      await api(`/connections/${conn.id}/sync`, { method: "POST" });
      loadConn(conn.id);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Could not start a sync");
    }
  }

  async function remove() {
    setActionError(null);
    try {
      await api(`/datasets/${id}`, { method: "DELETE" });
      router.push("/app");
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Could not delete");
    }
  }

  const grouped = conn && conn.dashboard_mode !== "separate";
  useEffect(() => {
    if (dashboardPage && grouped) router.replace(connectionDashboardPath(conn.id));
  }, [conn, dashboardPage, grouped, router]);
  const tab = grouped && selectedTab === "dashboard" ? "data" : selectedTab;
  const crumbs = [dashboardPage ? { href: DASHBOARDS_PATH, label: "Dashboards" } : { href: "/app", label: "Your data" }];
  if (error) return <div className="flex flex-col gap-6"><PageHeader crumbs={crumbs} title="Dashboard" /><Alert>{error}</Alert></div>;
  if (!ds) return (
    <div role="status" aria-label="Loading dataset" className="flex flex-col gap-8">
      <div className="flex flex-col gap-3"><Skeleton className="h-3 w-20" /><Skeleton className="h-7 w-64" /><Skeleton className="h-3 w-80" /></div>
      <Skeleton className="h-28 w-full rounded-2xl" />
      <Skeleton className="h-72 w-full rounded-2xl" />
    </div>
  );

  const stepIndex = STEPS.findIndex((s) => s.status === ds.status);
  const extraNote = ds.detail && ds.status === "ready" && ds.detail !== "Ready." ? ds.detail.replace(/^Ready\.\s*/, "") : null;
  const size = ds.row_count != null ? `${ds.row_count.toLocaleString()} rows · ${ds.columns.length} columns` : null;
  const settled = ds.status === "ready" || ds.status === "error";

  // Live data isn't copied, so nothing is cleaned
  const tabs = TABS.filter((t) => !(t.id === "cleaning" && ds.source === "live") && !(t.id === "dashboard" && grouped));
  const description = conn ? (
    <span className="flex flex-wrap items-center gap-x-1.5">
      {size && <>{size} ·</>}
      <span>From <Link href={`/app/connections#${conn.id}`} className="font-medium text-foreground hover:underline">{conn.name}</Link></span>
      {ds.source === "live" ? (
        <span title="pamoq reads this table from your database when it's needed. Rows aren't copied; results are kept briefly, encrypted.">· <span className="font-medium text-foreground">live</span>, not copied{conn.config.cache_minutes && Number(conn.config.cache_minutes) > 0 ? ` · results kept ${Number(conn.config.cache_minutes) >= 60 ? `${Number(conn.config.cache_minutes) / 60} h` : `${conn.config.cache_minutes} min`}` : ""}</span>
      ) : (
        <span>· {syncing ? (conn.status === "queued" ? "waiting to sync…" : "syncing now…") : `synced ${ago(conn.last_sync_at)}`}</span>
      )}
      <span>· {conn.schedule_text}</span>
    </span>
  ) : (
    <span>{size && <>{size} · </>}Uploaded {new Date(ds.created_at).toLocaleDateString()}</span>
  );

  const download = ds.status === "ready" && (
    <a href={`/api/v1/datasets/${ds.id}/export.csv`} download
      className="rounded-lg px-3 py-2.5 text-sm font-medium text-muted hover:text-foreground">Download CSV</a>
  );

  const actions = conn ? (
    <>
      {grouped && <Link href={connectionDashboardPath(conn.id)} className="rounded-lg px-3 py-2.5 text-sm font-medium text-accent hover:underline">Open dashboard</Link>}
      {download}
      {owner && <>
      <Button variant="secondary" onClick={syncNow} disabled={!!syncing}>
        {syncing && <Spinner />} {syncing ? "Syncing…" : "Sync now"}
      </Button>
      <Link href={`/app/connections#${conn.id}`} className="rounded-lg px-3 py-2.5 text-sm font-medium text-muted hover:text-foreground">
        Change schedule
      </Link>
      </>}
    </>
  ) : (
    <>
      {download}
      {owner && settled && !confirmDelete && <Button variant="ghost" onClick={() => setConfirmDelete(true)}>Delete</Button>}
    </>
  );

  return (
    <div className="flex flex-1 flex-col gap-8">
      <PageHeader crumbs={crumbs} title={ds.name} description={description} actions={actions} />

      {owner && confirmDelete && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-bad/30 bg-surface p-3 text-sm">
          <span>Delete <strong>{ds.name}</strong>, its dashboard and its saved questions? This can&apos;t be undone.</span>
          <span className="ml-auto flex gap-2">
            <Button variant="secondary" className="text-bad" onClick={remove}>Delete</Button>
            <Button variant="ghost" onClick={() => setConfirmDelete(false)}>Keep it</Button>
          </span>
        </div>
      )}
      {actionError && <Alert>{actionError}</Alert>}
      {conn?.status === "error" && conn.detail && <Alert>Last sync failed: {conn.detail}</Alert>}

      {stepIndex >= 0 && (
        <ol className="mx-auto flex w-full max-w-md flex-col gap-4 rounded-xl border border-line bg-surface p-6" aria-live="polite">
          {STEPS.map((s, i) => (
            <li key={s.status} className={`flex items-center gap-3 ${i > stepIndex ? "text-muted" : ""}`}>
              {i < stepIndex ? (
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-ok text-white"><Check className="h-3 w-3" aria-hidden /></span>
              ) : i === stepIndex ? (
                <Spinner className="h-5 w-5 text-accent" />
              ) : (
                <span className="h-5 w-5 rounded-full border-2 border-line" />
              )}
              {s.label}
            </li>
          ))}
          <BuildNote />
        </ol>
      )}

      {ds.status === "error" && <Alert>{ds.detail ?? "Something went wrong."}</Alert>}
      {extraNote && <Alert tone="warn">{extraNote}</Alert>}

      {(ds.status === "ready" || ds.status === "error") && (
        <section aria-label="Dataset details" className="flex flex-col gap-4">
          <div role="tablist" aria-label="Dataset views" className="flex gap-1 border-b border-line"
            onKeyDown={(e) => {
              if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
              const i = tabs.findIndex((t) => t.id === tab);
              const next = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length].id;
              setTab(next);
              document.getElementById(`dtab-${next}`)?.focus();
            }}>
            {tabs.map((t) => (
              <button key={t.id} id={`dtab-${t.id}`} type="button" role="tab" aria-selected={tab === t.id}
                aria-controls={`dpanel-${t.id}`} tabIndex={tab === t.id ? 0 : -1} onClick={() => { setTab(t.id); setCleaningFocus(null); }}
                className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === t.id ? "border-accent font-medium text-foreground" : "border-transparent text-muted hover:text-foreground"}`}>
                {t.label}
              </button>
            ))}
          </div>
          <div id={`dpanel-${tab}`} role="tabpanel" aria-labelledby={`dtab-${tab}`}>
            {tab === "dashboard" && ds.status === "ready" && (!ds.connection_id || conn) && <DatasetDashboard
              data={ds} version={dashVersion} onRebuild={rebuildNow} />}
            {tab === "data" && <DataPreview datasetId={ds.id} version={ds.updated_at} />}
            {tab === "columns" && <DatasetColumns ds={ds} onChanged={setDs} onShowCleaning={(label) => { setCleaningFocus(label); setTab("cleaning"); }}
              onRebuilt={() => { setTab("dashboard"); setReload((k) => k + 1); }} />}
            {tab === "cleaning" && <CleaningRecord key={cleaningFocus ?? "all"} record={ds.cleaning} focus={cleaningFocus} />}
          </div>
        </section>
      )}
    </div>
  );
}


// Honest about waiting: after a while, say it's slower than usual and that leaving is fine
function BuildNote() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setSlow(true), 75_000);
    return () => clearTimeout(t);
  }, []);
  return (
    <li className="pt-2 text-sm text-muted">
      {slow
        ? "This is taking longer than usual. You can reopen it from Dashboards."
        : "You can leave this page and reopen it from Dashboards."}
    </li>
  );
}
