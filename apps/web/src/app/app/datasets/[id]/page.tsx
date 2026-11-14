"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Dataset, type DatasetStatus } from "@/lib/api";
import { Alert, Button, Spinner } from "@/components/ui";
import { AskPanel } from "@/components/ask-panel";

const STEPS: { status: DatasetStatus; label: string }[] = [
  { status: "loading", label: "Saving your data" },
  { status: "analysing", label: "Analysing your columns" },
  { status: "building", label: "Building your dashboard" },
];

function prefersDark() {
  return typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches;
}

export default function DatasetPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [ds, setDs] = useState<Dataset | null>(null);
  const [embedUrl, setEmbedUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dashVersion, setDashVersion] = useState(0);

  // Poll while the dataset is being prepared
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let stop = false;
    const load = async () => {
      try {
        const d = await api<Dataset>(`/datasets/${id}`);
        if (stop) return;
        setDs(d);
        if (d.status !== "ready" && d.status !== "error") timer = setTimeout(load, 1500);
      } catch (e) {
        if (!stop) setError(e instanceof Error ? e.message : "Could not load this dataset");
      }
    };
    load();
    return () => { stop = true; clearTimeout(timer); };
  }, [id]);

  useEffect(() => {
    if (ds?.status !== "ready" || !ds.has_dashboard) return;
    api<{ url: string }>(`/datasets/${id}/embed?theme=${prefersDark() ? "dark" : "light"}`)
      .then((r) => setEmbedUrl(r.url))
      .catch((e) => setError(e.message));
  }, [ds?.status, ds?.has_dashboard, id, dashVersion]);

  async function remove() {
    if (!ds) return;
    await api(`/datasets/${id}`, { method: "DELETE" });
    router.push("/app");
  }

  if (error) return <Alert>{error}</Alert>;
  if (!ds) return <div className="flex flex-1 items-center justify-center text-muted"><Spinner /></div>;

  const stepIndex = STEPS.findIndex((s) => s.status === ds.status);
  const extraNote = ds.detail && ds.status === "ready" && ds.detail !== "Ready." ? ds.detail.replace(/^Ready\.\s*/, "") : null;

  return (
    <div className="flex flex-1 flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <Link href="/app" className="text-sm text-muted hover:text-foreground">← Your data</Link>
          <h1 className="text-2xl font-semibold tracking-tight">{ds.name}</h1>
          {ds.row_count != null && (
            <p className="text-sm text-muted">{ds.row_count.toLocaleString()} rows · {ds.columns.length} columns</p>
          )}
        </div>
        {(ds.status === "ready" || ds.status === "error") && (
          <Button variant="secondary" onClick={remove}>Delete</Button>
        )}
      </div>

      {stepIndex >= 0 && (
        <ol className="mx-auto flex w-full max-w-md flex-col gap-4 rounded-xl border border-line bg-surface p-6" aria-live="polite">
          {STEPS.map((s, i) => (
            <li key={s.status} className={`flex items-center gap-3 ${i > stepIndex ? "text-muted" : ""}`}>
              {i < stepIndex ? (
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-ok text-xs text-white">✓</span>
              ) : i === stepIndex ? (
                <Spinner className="h-5 w-5 text-accent" />
              ) : (
                <span className="h-5 w-5 rounded-full border-2 border-line" />
              )}
              {s.label}
            </li>
          ))}
          <p className="pt-2 text-sm text-muted">This usually takes under a minute.</p>
        </ol>
      )}

      {ds.status === "error" && <Alert>{ds.detail ?? "Something went wrong."}</Alert>}
      {extraNote && <Alert tone="warn">{extraNote}</Alert>}

      {ds.status === "ready" && <AskPanel datasetId={ds.id} onPinned={() => setDashVersion((v) => v + 1)} />}

      {ds.status === "ready" && <h2 className="pt-2 text-lg font-semibold">Dashboard</h2>}
      {ds.status === "ready" && (
        embedUrl ? (
          <iframe
            key={`${embedUrl}-${dashVersion}`}
            src={embedUrl}
            title={`${ds.name} dashboard`}
            className="min-h-[75vh] w-full flex-1 rounded-xl border border-line bg-surface"
          />
        ) : (
          <div className="flex flex-1 items-center justify-center text-muted"><Spinner /></div>
        )
      )}
    </div>
  );
}
