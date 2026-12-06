"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type DragEvent } from "react";
import { api, type Dataset, type Preview } from "@/lib/api";
import { trackOnboarding } from "@/lib/onboarding";
import { DataReview, type ReviewResult } from "@/components/data-review";
import { Alert, Spinner } from "@/components/ui";

const ACCEPT = ".csv,.tsv,.txt,.xlsx,.xls";

// Step 1: drop a file. Step 2: review cleaning, columns and types (DataReview). Step 3: create.
export function Uploader({ big = false, startWithSample = false }: { big?: boolean; startWithSample?: boolean }) {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState<null | "reading" | "creating">(null);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [sample, setSample] = useState(false);
  const [maxMb, setMaxMb] = useState<number | null>(null);

  // This server's upload limit (small servers set a lower one), checked before sending anything
  useEffect(() => {
    api<{ max_upload_mb: number }>("/datasets/limits").then((l) => setMaxMb(l.max_upload_mb)).catch(() => {});
  }, []);

  async function upload(file: File, isSample = false) {
    setError(null);
    if (maxMb && file.size > maxMb * 1024 * 1024) {
      return setError(`This file is ${(file.size / 2 ** 20).toFixed(0)} MB; the limit here is ${maxMb} MB. Split it, or connect the source directly (Google Sheets, a link or a database).`);
    }
    if (file.size === 0) return setError("This file is empty.");
    setBusy("reading");
    const form = new FormData();
    form.append("file", file);
    try {
      const p = await api<Preview>("/datasets/preview", { method: "POST", body: form });
      setPreview(p);
      setSample(isSample);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
    } finally {
      setBusy(null);
    }
  }

  async function create(review: ReviewResult) {
    if (!preview) return;
    setBusy("creating");
    setError(null);
    try {
      const ds = await api<Dataset>("/datasets", {
        method: "POST",
        body: JSON.stringify({ upload_id: preview.upload_id, ...review }),
      });
      if (!sample) trackOnboarding("data_added");
      // This page stays alive after we leave; start clean when someone comes back to add more data
      setPreview(null);
      setBusy(null);
      router.push(`/app/datasets/${ds.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
      setBusy(null);
    }
  }

  // No file to hand? A realistic sample lets anyone see pamoq work in a minute
  async function loadSample() {
    setError(null);
    setBusy("reading");
    try {
      const res = await fetch("/samples/kenya-branch-sales.csv");
      if (!res.ok) throw new Error("Sample unavailable");
      const blob = await res.blob();
      await upload(new File([blob], "Kenya branch sales.csv", { type: "text/csv" }), true);
    } catch {
      setError("Couldn't load the sample. Please try again.");
      setBusy(null);
    }
  }

  // "Sample data" goes straight to the review step: one click fewer
  const started = useRef(false);
  useEffect(() => {
    if (!startWithSample || started.current) return;
    started.current = true;
    void loadSample();
  });

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) upload(file);
  }

  if (preview) {
    return <DataReview preview={preview} busy={busy === "creating"} error={error}
      onCreate={create} onCancel={() => { setPreview(null); setError(null); }} />;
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
            <span className="text-sm text-muted">CSV or Excel{maxMb ? `, up to ${maxMb} MB` : ""}</span>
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
      <p className="text-center text-sm text-muted">
        No file to hand?{" "}
        <button type="button" onClick={loadSample} disabled={busy !== null}
          className="font-medium text-accent hover:underline disabled:opacity-50">
          Import sample sales data
        </button>
      </p>
      {error && <Alert>{error}</Alert>}
    </div>
  );
}
