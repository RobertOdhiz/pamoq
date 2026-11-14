"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type Dataset } from "@/lib/api";
import { useMe } from "@/components/session";
import { Uploader } from "@/components/uploader";
import { Button, Spinner } from "@/components/ui";
import { StatusBadge } from "@/components/status-badge";

export default function WorkspaceHome() {
  const me = useMe();
  const [datasets, setDatasets] = useState<Dataset[] | null>(null);
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    api<Dataset[]>("/datasets").then(setDatasets).catch(() => setDatasets([]));
  }, []);

  if (datasets === null) {
    return <div className="flex flex-1 items-center justify-center text-muted"><Spinner /></div>;
  }

  if (datasets.length === 0) {
    return (
      <div className="mx-auto flex w-full max-w-2xl flex-col gap-6 py-8">
        <div className="flex flex-col gap-2">
          <h1 className="text-2xl font-semibold tracking-tight">Welcome, {me.name.split(" ")[0]}</h1>
          <p className="text-muted">
            Start with a spreadsheet: sales, expenses, survey answers, anything with rows and columns.
            We&apos;ll turn it into a dashboard for you.
          </p>
        </div>
        <Uploader big />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">Your data</h1>
        {!adding && <Button onClick={() => setAdding(true)}>Add data</Button>}
      </div>
      {adding && <Uploader />}
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {datasets.map((d) => (
          <li key={d.id}>
            <Link
              href={`/app/datasets/${d.id}`}
              className="flex h-full flex-col gap-3 rounded-xl border border-line bg-surface p-4 transition hover:border-accent/60"
            >
              <div className="flex items-start justify-between gap-3">
                <span className="font-medium">{d.name}</span>
                <StatusBadge status={d.status} />
              </div>
              <span className="text-sm text-muted">
                {d.row_count != null ? `${d.row_count.toLocaleString()} rows · ` : ""}
                {d.columns.length} columns · added {new Date(d.created_at).toLocaleDateString()}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
