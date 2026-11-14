"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, type DragEvent } from "react";
import { api, type ColumnType, type Dataset, type Preview } from "@/lib/api";
import { Alert, Button, Spinner } from "@/components/ui";

const TYPE_LABELS: Record<ColumnType, string> = {
  text: "Text",
  integer: "Whole number",
  decimal: "Number",
  boolean: "Yes / No",
  date: "Date",
  timestamp: "Date & time",
};

const ACCEPT = ".csv,.tsv,.txt,.xlsx,.xls";

// Step 1: drop a file. Step 2: check the preview and column types. Step 3: create.
export function Uploader({ big = false }: { big?: boolean }) {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState<null | "reading" | "creating">(null);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [name, setName] = useState("");
  const [types, setTypes] = useState<ColumnType[]>([]);

  async function upload(file: File) {
    setError(null);
    setBusy("reading");
    const form = new FormData();
    form.append("file", file);
    try {
      const p = await api<Preview>("/datasets/preview", { method: "POST", body: form });
      setPreview(p);
      setName(p.suggested_name);
      setTypes(p.columns.map((c) => c.type));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
    } finally {
      setBusy(null);
    }
  }

  async function create() {
    if (!preview) return;
    setBusy("creating");
    setError(null);
    try {
      const ds = await api<Dataset>("/datasets", {
        method: "POST",
        body: JSON.stringify({ upload_id: preview.upload_id, name: name.trim() || preview.suggested_name, types }),
      });
      router.push(`/app/datasets/${ds.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
      setBusy(null);
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) upload(file);
  }

  if (preview) {
    return (
      <section className="flex flex-col gap-5 rounded-xl border border-line bg-surface p-4 sm:p-6">
        <div className="flex flex-col gap-1">
          <h2 className="text-lg font-semibold">Check your data</h2>
          <p className="text-sm text-muted">
            We found {preview.row_count.toLocaleString()} rows and {preview.columns.length} columns in{" "}
            <span className="font-medium text-foreground">{preview.filename}</span>. Fix any column types
            we guessed wrong, then create your dashboard.
          </p>
        </div>

        <label className="flex max-w-md flex-col gap-1.5 text-sm">
          <span className="font-medium">Name</span>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={100}
            className="rounded-lg border border-line bg-background px-3 py-2.5 text-base outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
          />
        </label>

        <div className="-mx-4 overflow-x-auto sm:mx-0 sm:rounded-lg sm:border sm:border-line">
          <table className="w-full min-w-max border-collapse text-sm">
            <thead>
              <tr className="bg-background">
                {preview.columns.map((c, i) => (
                  <th key={c.name} className="border-b border-line px-3 py-2 text-left align-top font-medium">
                    <div className="mb-1.5 whitespace-nowrap">{c.label}</div>
                    <select
                      aria-label={`Type of ${c.label}`}
                      value={types[i]}
                      onChange={(e) => setTypes(types.map((t, j) => (j === i ? (e.target.value as ColumnType) : t)))}
                      className="rounded-md border border-line bg-surface px-2 py-1 text-xs font-normal"
                    >
                      {preview.types.map((t) => (
                        <option key={t} value={t}>{TYPE_LABELS[t]}</option>
                      ))}
                    </select>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {preview.rows.map((row, r) => (
                <tr key={r} className="border-b border-line last:border-0">
                  {row.map((v, c) => (
                    <td key={c} className="max-w-64 truncate px-3 py-2 tabular-nums">
                      {v === null ? <span className="text-muted">-</span> : String(v)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {preview.row_count > preview.rows.length && (
          <p className="text-xs text-muted">Showing the first {preview.rows.length} rows.</p>
        )}

        {error && <Alert>{error}</Alert>}
        <div className="flex flex-wrap gap-2">
          <Button onClick={create} disabled={busy !== null}>
            {busy === "creating" && <Spinner />} Create dashboard
          </Button>
          <Button variant="secondary" onClick={() => setPreview(null)} disabled={busy !== null}>
            Choose another file
          </Button>
        </div>
      </section>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <button
        type="button"
        onClick={() => input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        disabled={busy !== null}
        className={`flex w-full flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed px-6 text-center transition ${
          big ? "py-20" : "py-10"
        } ${dragging ? "border-accent bg-accent/5" : "border-line bg-surface hover:border-accent/60"}`}
      >
        {busy === "reading" ? (
          <span className="flex items-center gap-2 text-muted"><Spinner /> Reading your file…</span>
        ) : (
          <>
            <span className="text-base font-medium">Drop a spreadsheet here, or click to choose one</span>
            <span className="text-sm text-muted">CSV or Excel, up to 50 MB</span>
          </>
        )}
      </button>
      <input
        ref={input}
        type="file"
        accept={ACCEPT}
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) upload(f);
        }}
      />
      {error && <Alert>{error}</Alert>}
    </div>
  );
}
