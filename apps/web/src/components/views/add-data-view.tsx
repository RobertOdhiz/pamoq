"use client";

import { CreditCard, Database, FileSpreadsheet, Link2, Network, Sheet, Wallet, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Connection, type ConnectorInfo, type Workspace } from "@/lib/api";
import { trackOnboarding } from "@/lib/onboarding";
import { ConnectForm } from "@/components/connect-form";
import { PageHeader } from "@/components/page-header";
import { useMe } from "@/components/session";
import { Alert, Button, Spinner } from "@/components/ui";
import { Uploader } from "@/components/uploader";

type Source = "upload" | "sample" | "google_sheets" | "url" | "api" | "database" | "paystack" | "flutterwave";
// Sample data isn't listed: the upload panel offers it ("No file to hand?"), and ?source=sample still works
const SOURCES: { id: Source; title: string; hint: string; icon: LucideIcon }[] = [
  { id: "upload", title: "Upload a file", hint: "Excel or CSV from your computer", icon: FileSpreadsheet },
  { id: "google_sheets", title: "Google Sheets", hint: "Stays in sync automatically", icon: Sheet },
  { id: "url", title: "JSON or CSV link", hint: "One web address", icon: Link2 },
  { id: "api", title: "API with routes", hint: "Several endpoints, one key", icon: Network },
  { id: "database", title: "Database", hint: "PostgreSQL, MySQL, MongoDB · read-only", icon: Database },
  { id: "paystack", title: "Paystack", hint: "Payments, customers, refunds", icon: CreditCard },
  { id: "flutterwave", title: "Flutterwave", hint: "Transactions, refunds, payouts", icon: Wallet },
];

// Every way to add data on one page: pick a source on the left, finish on the right.
// Click budget to a dashboard: Add data (1) → source (2) → Create / Connect (3).
export function AddDataView() {
  const params = useSearchParams();
  const router = useRouter();
  // The address decides the source (?source=…), so links like "Add connection" always open the right
  // tab, even when this page was kept alive in the background from an earlier visit
  const owned = useMe().workspace_role === "owner";
  const sources = owned ? SOURCES : SOURCES.filter((item) => item.id === "upload");
  const requested = params.get("source") as Source | null;
  const source: Source = requested && (requested === "sample" || sources.some((s) => s.id === requested)) ? requested : "upload";
  const [catalog, setCatalog] = useState<ConnectorInfo[]>([]);
  const [tz, setTz] = useState("UTC");
  const [building, setBuilding] = useState<Connection | null>(null);
  const [formKey, setFormKey] = useState(0);
  const connectionId = building?.id;
  const connectionDone = building?.status === "error" || building?.status === "ok";

  useEffect(() => {
    api<ConnectorInfo[]>("/connectors").then(setCatalog).catch(() => {});
    api<Workspace>("/workspace").then((w) => setTz(w.timezone)).catch(() => {});
  }, []);

  useEffect(() => {
    if (!connectionId || connectionDone) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function check() {
      const connection = await api<Connection>(`/connections/${connectionId}`).catch(() => null);
      if (stopped) return;
      if (connection?.datasets[0]) {
        setBuilding(null);
        setFormKey((key) => key + 1);
        router.push(`/app/datasets/${connection.datasets[0].id}`);
        return;
      }
      if (connection) setBuilding(connection);
      if (connection?.status !== "error" && connection?.status !== "ok") timer = setTimeout(check, 1500);
    }
    timer = setTimeout(check, 1000);
    return () => { stopped = true; clearTimeout(timer); };
  }, [connectionId, connectionDone, router]);

  function choose(id: Source) {
    if (id === source) return;
    setBuilding(null);
    router.replace(`/app/new?source=${id}`, { scroll: false });
  }

  const connector = catalog.find((c) => c.kind === source);
  const current = sources.find((s) => s.id === source);

  return (
    <div className="flex flex-col gap-8">
      <PageHeader crumbs={[{ href: "/app", label: "Your data" }]} title="Add data"
        description="Pick where your data is. pamoq builds the dashboard as soon as it arrives."
        actions={<Link href="/demo" className="text-sm font-medium text-accent hover:underline">Explore a sample dashboard</Link>} />

      <div className="grid gap-6 lg:grid-cols-[17rem_minmax(0,1fr)] lg:gap-10">
        <div role="tablist" aria-label="Data source" aria-orientation="vertical"
          className="grid grid-cols-2 gap-2 lg:flex lg:flex-col lg:self-start"
          onKeyDown={(e) => {
            if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"].includes(e.key)) return;
            e.preventDefault();
            const i = sources.findIndex((s) => s.id === source);
            const next = sources[(i + (e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : sources.length - 1)) % sources.length];
            choose(next.id);
            document.getElementById(`tab-${next.id}`)?.focus();
          }}>
          {sources.map((s) => {
            const active = s.id === source;
            return (
              <button key={s.id} id={`tab-${s.id}`} type="button" role="tab" aria-selected={active} aria-controls="source-panel"
                tabIndex={active ? 0 : -1} onClick={() => choose(s.id)}
                className={`flex items-start gap-3 rounded-xl border p-3 text-left transition ${active ? "border-accent bg-accent/5" : "border-line bg-surface hover:border-accent/50"}`}>
                <s.icon className={`mt-0.5 h-5 w-5 shrink-0 ${active ? "text-accent" : "text-muted"}`} />
                <span className="flex flex-col">
                  <span className="text-sm font-medium">{s.title}</span>
                  <span className="text-xs text-muted">{s.hint}</span>
                </span>
              </button>
            );
          })}
        </div>

        <section id="source-panel" role="tabpanel" aria-labelledby={`tab-${source}`}
          className="flex min-w-0 flex-col gap-5 rounded-2xl border border-line bg-surface p-5 sm:p-7">
          <div className="flex flex-col gap-1">
            <h2 className="text-lg font-semibold">{current?.title ?? "Sample data"}</h2>
            <p className="text-sm text-muted">
              {source === "upload" && "Drop a file, check what pamoq tidied, and create your dashboard."}
              {source === "sample" && "Realistic sales from six Kenyan branches over a year. Check it, then create the dashboard."}
              {connector && connector.description}
            </p>
          </div>
          {source === "upload" && <Uploader key="upload" />}
          {source === "sample" && <Uploader key="sample" startWithSample />}
          {source !== "upload" && source !== "sample" && (building ? (
            <div className="space-y-3 rounded-lg border border-line bg-background p-4 text-sm">
              <div role="status" className="flex items-center gap-3 font-medium">
                {!connectionDone && <Spinner className="text-accent" />}
                {building.name} · {building.status === "queued"
                  ? building.queue_position ? `Queued · position ${building.queue_position}` : "Queued"
                  : building.status === "syncing" ? "Fetching data"
                  : building.status === "error" ? "Sync needs attention"
                  : building.status === "ok" ? "Sync finished" : "Starting first sync"}
              </div>
              {building.status === "error" ? (
                <Alert>{building.detail ?? "The first sync failed. Open the connection to review it and try again."}</Alert>
              ) : (
                <p className="text-muted">{building.status === "ok"
                  ? "No dataset was created. Open the connection to check which data is available."
                  : "You can leave this page. Open the connection later to check its progress and find the dashboard."}</p>
              )}
              <div className="flex flex-wrap items-center gap-3">
                <Link href={`/app/connections#${building.id}`} className="font-medium text-accent hover:underline">View connection</Link>
                {connectionDone && <Button variant="ghost" onClick={() => setBuilding(null)}>Add another source</Button>}
              </div>
            </div>
          ) : connector ? (
            <ConnectForm key={`${connector.kind}-${formKey}`} connector={connector} tz={tz} onCreated={(connection) => {
              trackOnboarding("data_added");
              if (connection.datasets[0]) {
                setFormKey((key) => key + 1);
                router.push(`/app/datasets/${connection.datasets[0].id}`);
              } else {
                setBuilding(connection);
              }
            }} />
          ) : <Spinner className="text-muted" />)}
        </section>
      </div>
    </div>
  );
}
