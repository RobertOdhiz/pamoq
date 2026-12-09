"use client";

import { AlertTriangle, ChevronRight, Database, EyeOff, Lightbulb, Play, ShieldAlert, XCircle } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { api, ApiError, type Answer, type SchemaTable, type SqlCheck, type SqlProblem, type SqlSuggestions } from "@/lib/api";
import { Alert, Button, Spinner } from "@/components/ui";

const MONO = "font-mono text-[13px] leading-6";

// A SQL editor for people who prefer writing queries: line numbers, errors underlined where they
// are, a check on every pause (never runs anything), AI suggestions on request, and the table structure.
export function SqlEditor({ datasetId, contextDatasetId, table, onResult }: {
  datasetId?: string; contextDatasetId?: string; table?: string; onResult: (a: Answer) => void;
}) {
  const [sql, setSql] = useState(() => (table ? `SELECT *\nFROM ${table}\nLIMIT 100` : "SELECT\n  \nFROM "));
  const [check, setCheck] = useState<SqlCheck | null>(null);
  const [checking, setChecking] = useState(false);
  const [suggest, setSuggest] = useState<SqlSuggestions | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const area = useRef<HTMLTextAreaElement>(null);
  const mirror = useRef<HTMLPreElement>(null);
  const gutter = useRef<HTMLDivElement>(null);
  const statusId = useId();

  // Check on every pause in typing. Checking plans the query; it never runs it.
  useEffect(() => {
    if (!sql.trim()) return;
    let stop = false;
    const t = setTimeout(() => {
      setChecking(true);
      api<SqlCheck>("/sql/check", { method: "POST", body: JSON.stringify({ sql, dataset_id: datasetId, source_dataset_id: contextDatasetId }) })
        .then((r) => { if (!stop) setCheck(r); })
        .catch(() => {})
        .finally(() => { if (!stop) setChecking(false); });
    }, 600);
    return () => { stop = true; clearTimeout(t); };
  }, [sql, datasetId, contextDatasetId]);

  const errors = (check?.problems ?? []).filter((p) => p.kind !== "warning");
  const marked = errors.find((p) => p.start !== null && p.end !== null);
  const lines = sql.split("\n").length;

  function syncScroll() {
    if (!area.current) return;
    if (mirror.current) { mirror.current.scrollTop = area.current.scrollTop; mirror.current.scrollLeft = area.current.scrollLeft; }
    if (gutter.current) gutter.current.scrollTop = area.current.scrollTop;
  }

  function insert(text: string) {
    const el = area.current;
    if (!el) return;
    const { selectionStart: a, selectionEnd: b } = el;
    const next = sql.slice(0, a) + text + sql.slice(b);
    setSql(next);
    requestAnimationFrame(() => { el.focus(); el.setSelectionRange(a + text.length, a + text.length); });
  }

  function jump(p: SqlProblem) {
    const el = area.current;
    if (!el || p.start === null) return;
    el.focus();
    el.setSelectionRange(p.start, p.end ?? p.start + 1);
  }

  async function run() {
    setRunning(true); setError(null);
    try {
      const a = await api<Answer>("/sql/run", { method: "POST", body: JSON.stringify({ sql, dataset_id: datasetId, source_dataset_id: contextDatasetId, title: title || undefined }) });
      onResult(a);
    } catch (e) {
      setError(e instanceof ApiError || e instanceof Error ? e.message : "Couldn't run the query");
    } finally {
      setRunning(false);
    }
  }

  async function askSuggestions() {
    setSuggesting(true); setError(null);
    try {
      setSuggest(await api<SqlSuggestions>("/sql/suggest", { method: "POST", body: JSON.stringify({ sql, dataset_id: datasetId, source_dataset_id: contextDatasetId }) }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Suggestions aren't available right now");
    } finally {
      setSuggesting(false);
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_16rem]">
      <div className="flex min-w-0 flex-col gap-3">
        <div className="relative flex overflow-hidden rounded-lg border border-line bg-background focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/20">
          <div ref={gutter} aria-hidden className={`${MONO} max-h-80 select-none overflow-hidden border-r border-line px-2 py-2 text-right text-muted`}>
            {Array.from({ length: lines }, (_, i) => (
              <div key={i} className={marked?.line === i + 1 ? "text-bad" : ""}>{i + 1}</div>
            ))}
          </div>
          <div className="relative min-w-0 flex-1">
            {/* The same text behind the editor, with the error underlined in place */}
            <pre ref={mirror} aria-hidden className={`${MONO} pointer-events-none absolute inset-0 m-0 overflow-hidden whitespace-pre px-3 py-2 text-transparent`}>
              {marked ? <>
                {sql.slice(0, marked.start!)}
                <span className="rounded-sm bg-bad/15 underline decoration-bad decoration-wavy decoration-2 underline-offset-4">{sql.slice(marked.start!, marked.end!) || " "}</span>
                {sql.slice(marked.end!)}
              </> : sql}{"\n"}
            </pre>
            <textarea ref={area} value={sql} onChange={(e) => setSql(e.target.value)} onScroll={syncScroll}
              rows={Math.min(Math.max(lines, 6), 13)} spellCheck={false} autoCapitalize="off" autoCorrect="off"
              aria-label="SQL query" aria-invalid={errors.length > 0} aria-describedby={statusId}
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key === "Enter") { e.preventDefault(); if (check?.ok) run(); }
                if (e.key === "Tab" && !e.shiftKey) { e.preventDefault(); insert("  "); }
              }}
              className={`${MONO} relative block max-h-80 w-full resize-y whitespace-pre bg-transparent px-3 py-2 text-foreground caret-[var(--accent)] outline-none`} />
          </div>
        </div>

        <div id={statusId} aria-live="polite" className="flex flex-col gap-1.5 text-sm">
          {checking && !check && <span className="flex items-center gap-2 text-muted"><Spinner /> Checking…</span>}
          {check?.ok && errors.length === 0 && (
            <span className="text-ok">Valid: checked against your tables without running it.{checking ? " Re-checking…" : ""}</span>
          )}
          {(check?.problems ?? []).map((p, i) => (
            <button key={i} type="button" onClick={() => jump(p)} disabled={p.start === null}
              className={`flex items-start gap-2 text-left ${p.kind === "warning" ? "text-warn" : "text-bad"} disabled:cursor-default`}>
              {p.kind === "safety" ? <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
                : p.kind === "warning" ? <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
                : <XCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />}
              <span>{p.line ? <span className="font-mono text-xs">Line {p.line}, col {p.col}: </span> : null}{p.message}</span>
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Name this result (optional)" maxLength={120}
            aria-label="Name this result" className="min-w-0 flex-1 rounded-lg border border-line bg-background px-3 py-2 text-sm outline-none focus:border-accent" />
          <Button onClick={run} disabled={running || !check?.ok} title="Run (Ctrl/⌘ + Enter)">
            {running ? <Spinner /> : <Play className="h-4 w-4" aria-hidden />} Run
          </Button>
          <Button variant="secondary" onClick={askSuggestions} disabled={suggesting || !sql.trim()}>
            {suggesting ? <Spinner /> : <Lightbulb className="h-4 w-4" aria-hidden />} Suggest improvements
          </Button>
        </div>
        {error && <Alert>{error}</Alert>}

        {suggest && (
          <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-3 text-sm">
            <p className="flex items-center gap-2 font-medium"><Lightbulb className="h-4 w-4 text-accent" aria-hidden /> Suggestions</p>
            {suggest.suggestions.length === 0
              ? <p className="text-muted">Nothing to improve: the query looks right.</p>
              : <ul className="flex flex-col gap-1">{suggest.suggestions.map((s, i) => (
                  <li key={i}>{s.line ? <span className="font-mono text-xs text-muted">Line {s.line}: </span> : null}{s.message}</li>))}</ul>}
            {suggest.improved_sql && (
              <details className="text-xs">
                <summary className="cursor-pointer text-accent">See the suggested query</summary>
                <pre className={`${MONO} mt-2 overflow-x-auto rounded-md bg-background p-2`}>{suggest.improved_sql}</pre>
                <Button variant="secondary" className="mt-2 px-3 py-1.5 text-xs" onClick={() => { setSql(suggest.improved_sql!); setSuggest(null); }}>Use it</Button>
              </details>
            )}
            <p className="text-xs text-muted">Suggestions come from AI and can be wrong. The check above is exact.</p>
          </div>
        )}
        <p className="text-xs text-muted">Queries run read-only and are always rolled back: they can&apos;t change your data. One SELECT on your own tables, up to 5,000 rows.</p>
      </div>
      <SchemaBrowser preferred={table} datasetId={contextDatasetId ?? datasetId} onInsert={insert} />
    </div>
  );
}

// Every table you can query, its columns and a few rows. Click a name to insert it at the cursor.
// For a live database's dataset, the browser shows that database's tables (they can't be mixed with others)
export function SchemaBrowser({ preferred, datasetId, onInsert }: { preferred?: string; datasetId?: string; onInsert: (text: string) => void }) {
  const [tables, setTables] = useState<SchemaTable[] | null>(null);
  const [showHidden, setShowHidden] = useState(false);
  const [sample, setSample] = useState<string | null>(null);
  useEffect(() => {
    api<SchemaTable[]>(`/schema${datasetId ? `?dataset_id=${datasetId}` : ""}`).then(setTables).catch(() => setTables([]));
  }, [datasetId]);
  const sorted = useMemo(() => [...(tables ?? [])].sort((a, b) => Number(b.table === preferred) - Number(a.table === preferred)), [tables, preferred]);

  return (
    <aside aria-label="Your tables" className="flex max-h-[32rem] flex-col gap-2 overflow-auto rounded-lg border border-line bg-surface p-3 text-sm">
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-1.5 font-medium"><Database className="h-4 w-4 text-muted" aria-hidden /> Your tables</span>
        <label className="flex items-center gap-1 text-xs text-muted" title="Columns switched off for analysis">
          <input type="checkbox" checked={showHidden} onChange={(e) => setShowHidden(e.target.checked)} className="accent-[var(--accent)]" /> Hidden
        </label>
      </div>
      {!tables && <Spinner className="text-muted" />}
      {sorted.map((t) => {
        const cols = t.columns.filter((c) => showHidden || c.analysed);
        const hiddenCount = t.columns.length - t.columns.filter((c) => c.analysed).length;
        return (
          <details key={t.table} open={t.table === preferred} className="group">
            <summary className="flex cursor-pointer list-none items-center gap-1 rounded-md py-1 hover:text-accent [&::-webkit-details-marker]:hidden">
              <ChevronRight className="h-3.5 w-3.5 shrink-0 transition-transform group-open:rotate-90" aria-hidden />
              <span className="min-w-0 truncate" title={t.name}>{t.name}</span>
              <span className="ml-auto shrink-0 text-xs text-muted tabular-nums">{t.rows?.toLocaleString()}</span>
            </summary>
            <div className="flex flex-col gap-0.5 pb-2 pl-5">
              <button type="button" onClick={() => onInsert(t.table)} className="self-start font-mono text-xs text-accent hover:underline" title="Insert table name">{t.table}</button>
              {cols.map((c) => (
                <button key={c.name} type="button" onClick={() => onInsert(c.name)} title={`Insert ${c.name}${c.label !== c.name ? ` (${c.label})` : ""}`}
                  className={`flex items-center justify-between gap-2 rounded px-1 py-0.5 text-left hover:bg-background ${c.analysed ? "" : "text-muted"}`}>
                  <span className="flex min-w-0 items-center gap-1 font-mono text-xs">
                    {!c.analysed && <EyeOff className="h-3 w-3 shrink-0" aria-label="hidden from analysis" />}
                    <span className="truncate">{c.name}</span>
                  </span>
                  <span className="shrink-0 text-[11px] text-muted">{c.type}</span>
                </button>
              ))}
              {!showHidden && hiddenCount > 0 && <span className="px-1 text-[11px] text-muted">{hiddenCount} hidden column{hiddenCount === 1 ? "" : "s"}</span>}
              {t.sample && (
                <button type="button" onClick={() => setSample(sample === t.table ? null : t.table)} className="mt-1 self-start text-xs text-accent hover:underline">
                  {sample === t.table ? "Hide sample rows" : "Sample rows"}
                </button>
              )}
              {sample === t.table && t.sample && (
                <div className="mt-1 max-w-full overflow-x-auto rounded border border-line">
                  <table className="text-[11px]">
                    <thead><tr>{t.sample.columns.filter((n) => showHidden || t.columns.find((c) => c.name === n)?.analysed !== false).map((n) => <th key={n} className="border-b border-line px-1.5 py-1 text-left font-medium">{n}</th>)}</tr></thead>
                    <tbody>{t.sample.rows.map((r, i) => (
                      <tr key={i}>{r.map((v, j) => (showHidden || t.columns.find((c) => c.name === t.sample!.columns[j])?.analysed !== false)
                        ? <td key={j} className="max-w-32 truncate border-b border-line px-1.5 py-1">{v === null ? "" : String(v)}</td> : null)}</tr>
                    ))}</tbody>
                  </table>
                </div>
              )}
            </div>
          </details>
        );
      })}
    </aside>
  );
}
