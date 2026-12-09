"use client";

import Link from "next/link";
import { IssueActions } from "@/components/issue-actions";

import { CheckCircle2, Code2, Info, LayoutDashboard, MessageSquare, MinusCircle, RotateCcw, SlidersHorizontal, Undo2, X, XCircle } from "lucide-react";
import { SqlEditor } from "@/components/sql-editor";
import { ChartControls } from "@/components/chart-controls";
import { DashboardAskLayout } from "@/components/dashboard-ask-layout";
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ApiError, api, type AgentCheck, type Answer, type ChartKind, type ChartView, type DashboardChange } from "@/lib/api";
import { trackOnboarding } from "@/lib/onboarding";
import { AnswerChart, DataTable } from "@/components/answer-chart";
import { Feedback } from "@/components/feedback";
import { Alert, Button, Spinner } from "@/components/ui";

const THINKING = ["Writing a query…", "Checking it safely…", "Dry-running it…", "Reviewing the logic…", "Verifying the result…", "Preparing the chart…"];

// One dataset (datasetId) or the whole workspace (no datasetId: questions may span datasets)
export function AskPanel({ datasetId, sqlDatasetId, table, onPinned, label = "Ask a question about this data", placeholder, starters = [], floating = false, scope }: {
  datasetId?: string; sqlDatasetId?: string; table?: string; onPinned: () => void; label?: string; placeholder?: string; starters?: string[];
  floating?: boolean; scope?: ReactNode;
}) {
  // Ask in words, or write SQL yourself; remembered per browser
  const [mode, setModeState] = useState<"words" | "sql">(() => {
    try { return (localStorage.getItem("pamoq.askMode") as "words" | "sql") || "words"; } catch { return "words"; }
  });
  const [sqlOpened, setSqlOpened] = useState(mode === "sql");
  const setMode = (m: "words" | "sql") => {
    setModeState(m);
    if (m === "sql") setSqlOpened(true);
    try { localStorage.setItem("pamoq.askMode", m); } catch { /* private mode */ }
  };
  const base = datasetId ? `/datasets/${datasetId}` : "/across";
  const [question, setQuestion] = useState("");
  const [suggestions, setSuggestions] = useState<string[]>(starters);
  const [answers, setAnswers] = useState<Answer[]>([]);
  const [resultVersion, setResultVersion] = useState(0);
  const [history, setHistory] = useState<Answer[]>([]);
  const [hasAsked, setHasAsked] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [errorReference, setErrorReference] = useState<string | null>(null);
  const [failedChecks, setFailedChecks] = useState<AgentCheck[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const inputId = useId();

  useEffect(() => {
    let active = true;
    if (datasetId) api<string[]>(`/datasets/${datasetId}/suggestions`).then((items) => {
      if (active && items.length > 0) setSuggestions(items);
    }).catch(() => {});
    api<Answer[]>(`${base}/questions`).then((items) => {
      if (!active) return;
      setHistory(items);
      setHasAsked((previous) => previous === true || items.length > 0);
    }).catch(() => {});
    return () => { active = false; };
  }, [datasetId, base]);

  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => setStep((s) => Math.min(s + 1, THINKING.length - 1)), 2500);
    return () => clearInterval(t);
  }, [busy]);

  function addAnswer(answer: Answer) {
    setHasAsked(true);
    trackOnboarding("workspace_answer");
    setAnswers((prev) => [answer, ...prev]);
    setHistory((prev) => [answer, ...prev.filter((h) => h.id !== answer.id)]);
    setResultVersion((version) => version + 1);
  }

  async function ask(q: string) {
    const text = q.trim();
    if (text.length < 3 || busy) return;
    setQuestion(text);
    setStep(0);
    setBusy(true);
    setError(null);
    setErrorReference(null);
    setFailedChecks([]);
    try {
      const a = await api<Answer | DashboardChange>(`${base}/ask`, {
        method: "POST",
        body: JSON.stringify({ question: text }),
      });
      if ("kind" in a && a.kind === "dashboard") {
        // A request to change the dashboard: show what changed (with Undo) and redraw it now
        setChanges((prev) => [{ ...a, key: `${Date.now()}`, request: text }, ...prev]);
        if (a.added.length) setHistory((prev) => [...a.added, ...prev]);
        setResultVersion((version) => version + 1);
        onPinned();
      } else {
        const ans = a as Answer & { pinned_now?: boolean };
        addAnswer(ans);
        if (ans.pinned_now) onPinned();
      }
      setQuestion("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
      setErrorReference(e instanceof ApiError ? e.reference : null);
      setFailedChecks(e instanceof ApiError ? e.checks : []);
    } finally {
      setBusy(false);
      input.current?.focus({ preventScroll: true });
    }
  }

  async function reopen(h: Answer) {
    if (answers.some((a) => a.id === h.id)) {
      setResultVersion((version) => version + 1);
      return;
    }
    try {
      const a = await api<Answer>(`/questions/${h.id}`);
      setAnswers((prev) => [a, ...prev]);
      setResultVersion((version) => version + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load that answer");
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    ask(question);
  }

  function markPinned(id: string, pinned: boolean) {
    if (pinned) trackOnboarding("answer_pinned");
    const upd = (list: Answer[]) => list.map((a) => (a.id === id ? { ...a, pinned } : a));
    setAnswers(upd);
    setHistory(upd);
    onPinned();
  }

  const earlier = history.filter((h) => !answers.some((a) => a.id === h.id)).slice(0, 6);
  const tableUse = new Map<string, number>();
  const relationships = new Map<string, number>();
  for (const answer of history) {
    const tables = [...new Set(answer.used_tables ?? [])];
    for (const name of tables) tableUse.set(name, (tableUse.get(name) ?? 0) + 1);
    if (tables.length > 1) {
      const label = tables.join(" + ");
      relationships.set(label, (relationships.get(label) ?? 0) + 1);
    }
  }
  const [changes, setChanges] = useState<(DashboardChange & { key: string; request: string; undone?: boolean })[]>([]);
  const layoutUrl = datasetId ? `/datasets/${datasetId}/layout` : "/across/layout";

  async function undo(key: string) {
    const c = changes.find((x) => x.key === key);
    if (!c) return;
    await Promise.all([
      api(layoutUrl, { method: "PUT", body: JSON.stringify(c.previous_layout) }),
      ...c.added.map((a) => api(`/questions/${a.id}/pin`, { method: "DELETE" })),
    ]).catch(() => {});
    setChanges((list) => list.map((x) => (x.key === key ? { ...x, undone: true } : x)));
    onPinned();
  }
  const [confirmClear, setConfirmClear] = useState(false);

  async function forget(id: string) {
    setHistory((list) => list.filter((h) => h.id !== id));
    await api(`/questions/${id}`, { method: "DELETE" }).catch(() => {});
  }

  async function clearHistory() {
    setConfirmClear(false);
    try {
      await api(`${base}/questions`, { method: "DELETE" });
      setHistory((list) => list.filter((h) => h.pinned));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't clear the history");
    }
  }

  const firstQuestion = datasetId && hasAsked === false ? suggestions[0] : undefined;

  const composer = (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div role="radiogroup" aria-label="How to ask" className="flex w-fit rounded-lg border border-line p-0.5 text-sm">
        {([["words", "Ask in words"], ["sql", "Write SQL"]] as const).map(([m, text]) => (
          <button key={m} type="button" role="radio" aria-checked={mode === m} onClick={() => setMode(m)}
            className={`flex items-center gap-1.5 rounded-md px-3 py-1 ${mode === m ? "bg-surface font-medium shadow-sm" : "text-muted hover:text-foreground"}`}>
            {m === "sql" ? <Code2 className="h-3.5 w-3.5" aria-hidden /> : <MessageSquare className="h-3.5 w-3.5" aria-hidden />} {text}
          </button>
        ))}
        </div>
        {scope}
      </div>
      {sqlOpened && (
        <div hidden={mode !== "sql"} className="rounded-xl border border-line bg-surface p-4">
          <SqlEditor datasetId={datasetId} contextDatasetId={sqlDatasetId} table={table} onResult={addAnswer} />
        </div>
      )}
      <form hidden={mode !== "words"} onSubmit={onSubmit} className="flex flex-col gap-3 rounded-xl border border-line bg-surface p-4">
        <label htmlFor={inputId} className="font-medium">{label}</label>
        {firstQuestion && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg bg-accent/5 p-3">
            <span className="text-sm font-medium">Try your first question</span>
            <button type="button" disabled={busy} onClick={() => ask(firstQuestion)}
              className="rounded-lg border border-accent/30 bg-surface px-3 py-2 text-left text-sm font-medium text-accent hover:bg-accent/10 disabled:opacity-60">
              {firstQuestion}
            </button>
          </div>
        )}
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            id={inputId}
            ref={input}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={placeholder ?? "e.g. Which region sold the most last quarter?"}
            maxLength={500}
            disabled={busy}
            className="min-w-0 flex-1 rounded-lg border border-line bg-background px-3 py-2.5 text-base outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
          />
          <Button type="submit" disabled={busy || question.trim().length < 3}>
            {busy ? <><Spinner /> {THINKING[step]}</> : "Ask"}
          </Button>
        </div>
        {!busy && answers.length === 0 && !firstQuestion && suggestions.length > 0 && (
          <div className="flex flex-wrap gap-2">
            <span className="text-sm text-muted">Try:</span>
            {suggestions.map((s) => (
              <button key={s} type="button" onClick={() => ask(s)}
                className="rounded-full border border-line px-3 py-1 text-sm transition hover:border-accent/60 hover:text-accent">
                {s}
              </button>
            ))}
          </div>
        )}
        {error && <>
          <Alert>{error}</Alert>
          {/AI provider|Platform AI|selected AI provider/i.test(error) && <Link href="/app/settings#ai-providers" className="w-fit text-sm font-medium text-accent hover:underline">Connect your own AI provider</Link>}
          {failedChecks.length > 0 && <details open className="rounded-md bg-background p-3 text-sm">
            <summary className="cursor-pointer font-medium">Model plan and checks</summary>
            <p className="mt-2 text-xs text-muted">The query intent and validation steps pamoq recorded for this attempt.</p>
            <ol className="mt-3 flex flex-col gap-2" aria-label="Steps pamoq took">
              {failedChecks.map((check, i) => {
                const Icon = check.status === "passed" ? CheckCircle2 : check.status === "revised" ? RotateCcw : check.status === "failed" ? XCircle : MinusCircle;
                const tone = check.status === "passed" ? "text-ok" : check.status === "revised" ? "text-warn" : check.status === "failed" ? "text-bad" : "text-muted";
                return <li key={i} className="flex items-start gap-2">
                  <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${tone}`} aria-hidden />
                  <span><span className="font-medium">{check.agent}</span>{" "}<span className="text-muted">{check.note}</span></span>
                </li>;
              })}
            </ol>
          </details>}
          {errorReference && <div className="flex flex-col gap-2"><p className="break-all text-xs text-muted">Reference <code>{errorReference}</code></p><IssueActions reference={errorReference} /></div>}
        </>}
        <p className="text-xs text-muted">Ask a question, or change the dashboard: “add a pie chart of orders per status”, “plot sales over time”, “remove the payment method chart”, “rename Sales by branch to Branch sales”. Any chart can go on the dashboard with <span className="font-medium">Pin to dashboard</span>.</p>
      </form>
    </div>
  );
  const results = (
    <div className="flex min-w-0 flex-col gap-4">
      {changes.map((c) => (
        <div key={c.key} role="status" className="flex flex-col gap-2 rounded-xl border border-line bg-surface p-4 text-sm">
          <div className="flex items-start justify-between gap-3">
            <span className="flex items-start gap-2">
              <LayoutDashboard className="mt-0.5 h-4 w-4 shrink-0 text-accent" aria-hidden />
              <span className="flex flex-col gap-1">
                <span className="text-muted">“{c.request}”</span>
                <ul className="flex flex-col gap-0.5">{c.done.map((d, i) => <li key={i} className={c.undone ? "line-through text-muted" : ""}>{d}</li>)}</ul>
              </span>
            </span>
            <span className="flex shrink-0 gap-2">
              {!c.undone && (c.added.length > 0 || c.done.some((d) => /^(Removed|Brought|Changed|Made|Moved|Added)/.test(d))) && (
                <button type="button" onClick={() => undo(c.key)} className="flex items-center gap-1 font-medium text-accent hover:underline">
                  <Undo2 className="h-4 w-4" aria-hidden /> Undo
                </button>
              )}
              {c.undone && <span className="text-muted">Undone</span>}
              <button type="button" onClick={() => setChanges((list) => list.filter((x) => x.key !== c.key))} aria-label="Dismiss" className="text-muted hover:text-foreground">
                <X className="h-4 w-4" aria-hidden />
              </button>
            </span>
          </div>
        </div>
      ))}
      {answers.length > 0 && (
        <div className="-mb-2 flex justify-end">
          <button type="button" onClick={() => setAnswers([])} className="flex items-center gap-1 text-sm text-muted hover:text-foreground">
            <X className="h-4 w-4" aria-hidden /> Clear {answers.length === 1 ? "answer" : "answers"}
          </button>
        </div>
      )}
      {answers.map((a) => <AnswerCard key={a.id} answer={a} onPinned={(p) => markPinned(a.id, p)} />)}

      {tableUse.size > 0 && <details className="rounded-xl border border-line bg-surface p-4 text-sm"><summary className="cursor-pointer font-medium">Tables used in your questions</summary><div className="mt-3 flex flex-wrap gap-2">{[...tableUse].sort((a, b) => b[1] - a[1]).map(([name, count]) => <span key={name} className="rounded-full border border-line bg-background px-3 py-1"><code>{name}</code> <span className="text-muted">· {count}</span></span>)}</div>{relationships.size > 0 && <><h4 className="mt-4 font-medium">Tables used together</h4><div className="mt-2 flex flex-wrap gap-2">{[...relationships].sort((a, b) => b[1] - a[1]).map(([name, count]) => <span key={name} className="rounded-full border border-line bg-background px-3 py-1">{name} <span className="text-muted">· {count}</span></span>)}</div></>}</details>}

      {earlier.length > 0 && (
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-medium text-muted">Earlier questions</h3>
            {confirmClear ? (
              <span className="flex items-center gap-2 text-sm">
                <span className="text-muted">Clear all earlier questions? Pinned answers stay.</span>
                <button type="button" onClick={clearHistory} className="font-medium text-bad hover:underline">Clear</button>
                <button type="button" onClick={() => setConfirmClear(false)} className="text-muted hover:text-foreground">Keep</button>
              </span>
            ) : (
              <button type="button" onClick={() => setConfirmClear(true)} className="text-sm text-muted hover:text-foreground">Clear history</button>
            )}
          </div>
          <ul className="flex flex-wrap gap-2">
            {earlier.map((h) => (
              <li key={h.id} className="flex items-stretch overflow-hidden rounded-lg border border-line bg-surface hover:border-accent/60">
                <button type="button" onClick={() => reopen(h)} className="px-3 py-1.5 text-left text-sm">
                  {h.question}
                </button>
                <button type="button" onClick={() => forget(h.id)} aria-label={`Remove “${h.question}” from history${h.pinned ? " and the dashboard" : ""}`}
                  title={h.pinned ? "Also removes it from the dashboard" : "Remove from history"}
                  className="border-l border-line px-2 text-muted hover:text-foreground">
                  <X className="h-3.5 w-3.5" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );

  if (floating) return <DashboardAskLayout composer={composer} results={results} resultVersion={resultVersion}
    hasResults={!!(answers.length || changes.length || earlier.length)} />;
  return <section className="flex flex-col gap-4" aria-label="Ask a question">{composer}{results}</section>;
}

// onPinned(true) when the answer was added to the dashboard, onPinned(false) when it was taken off
export function AnswerCard({ answer, onPinned }: { answer: Answer; onPinned: (pinned: boolean) => void }) {
  const [view, setView] = useState<"chart" | "table">(answer.chart === "table" ? "table" : "chart");
  // The person's chart: type, axis and numbers. Saved with the answer, so a pinned chart keeps it.
  const [cv, setCv] = useState<ChartView & { chart: ChartKind }>({
    chart: answer.view?.chart ?? answer.chart, x: answer.view?.x ?? null, y: answer.view?.y ?? null });
  const [customise, setCustomise] = useState(false);
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  function changeView(v: ChartView & { chart: ChartKind }) {
    setCv(v);
    if (v.chart === "table") setView("table"); else setView("chart");
    if (saveTimer.current) clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(() => {
      api(`/questions/${answer.id}/view`, { method: "PUT", body: JSON.stringify(v) }).catch(() => {});
    }, 500);
  }
  const [showHow, setShowHow] = useState(false);
  const [pinning, setPinning] = useState(false);
  const [pinError, setPinError] = useState<string | null>(null);
  const rows = answer.rows ?? [];

  async function pin(on: boolean) {
    setPinning(true);
    setPinError(null);
    try {
      await api(`/questions/${answer.id}/pin`, { method: on ? "POST" : "DELETE" });
      onPinned(on);
    } catch (e) {
      setPinError(e instanceof Error ? e.message : on ? "Couldn't add it to the dashboard" : "Couldn't take it off the dashboard");
    } finally {
      setPinning(false);
    }
  }

  return (
    <article className="flex flex-col gap-4 rounded-xl border border-line bg-surface p-4 sm:p-5">
      <header className="flex flex-col gap-1">
        <p className="text-sm text-muted">{answer.question}</p>
        <h3 className="text-lg font-semibold leading-snug">{answer.summary}</h3>
        {!!answer.used_tables?.length && <p className="text-xs text-muted">Answered from {answer.used_tables.join(" + ")}</p>}
        <div className="mt-2 flex flex-wrap items-center gap-2 self-start">
          {answer.pinned ? (
            <>
              <Feedback show>On your dashboard</Feedback>
              <Button variant="ghost" onClick={() => pin(false)} disabled={pinning}>
                {pinning && <Spinner />} Remove from dashboard
              </Button>
            </>
          ) : (
            <Button onClick={() => pin(true)} disabled={pinning}>
              {pinning ? <Spinner /> : <LayoutDashboard className="h-4 w-4" aria-hidden />} Pin to dashboard
            </Button>
          )}
        </div>
      </header>

      {answer.note && (
        <p className="flex items-start gap-2 rounded-lg border border-line bg-background px-3 py-2 text-sm">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-accent" aria-hidden /> {answer.note}
        </p>
      )}
      {answer.warning && <Alert tone="warn">Not fully verified: {answer.warning}</Alert>}
      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-3">
          <div className="flex min-w-0 flex-col">
            <p className="text-sm font-medium">{answer.title}</p>
            {answer.subtitle && <p className="text-xs text-muted">{answer.subtitle}</p>}
          </div>
          <span className="flex shrink-0 items-center gap-2">
          {rows.length > 0 && (
            <button type="button" onClick={() => setCustomise((c) => !c)} aria-expanded={customise}
              className={`flex items-center gap-1 rounded-lg px-2 py-1 text-xs ${customise ? "bg-background font-medium" : "text-muted hover:text-foreground"}`}>
              <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden /> Customise
            </button>
          )}
          {cv.chart !== "table" && rows.length > 0 && (
            <div className="flex rounded-lg border border-line p-0.5 text-xs" role="tablist" aria-label="View">
              {(["chart", "table"] as const).map((v) => (
                <button key={v} type="button" role="tab" aria-selected={view === v} onClick={() => setView(v)}
                  className={`rounded-md px-2.5 py-1 capitalize ${view === v ? "bg-background font-medium" : "text-muted"}`}>
                  {v}
                </button>
              ))}
            </div>
          )}
          </span>
        </div>
        {customise && <ChartControls columns={answer.columns} value={cv} onChange={changeView} />}
        {view === "chart" && cv.chart !== "table"
          ? <AnswerChart chart={cv.chart} columns={answer.columns} rows={rows} x={cv.x} y={cv.y} />
          : <DataTable columns={answer.columns} rows={rows} />}
      </div>

      {showHow && (
        <div className="flex flex-col gap-3 rounded-md bg-background p-3 text-sm">
          <p>{answer.explanation}</p>
          {answer.checks?.length > 0 && (
            <ol className="flex flex-col gap-1.5" aria-label="How the answer was checked">
              {answer.checks.map((c, i) => {
                const Icon = c.status === "passed" ? CheckCircle2 : c.status === "revised" ? RotateCcw : c.status === "failed" ? XCircle : MinusCircle;
                const tone = c.status === "passed" ? "text-ok" : c.status === "revised" ? "text-warn" : c.status === "failed" ? "text-bad" : "text-muted";
                return (
                  <li key={i} className="flex items-start gap-2">
                    <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${tone}`} aria-hidden />
                    <span><span className="font-medium">{c.agent}</span>{" "}
                      <span className="sr-only">{c.status}</span><span className="text-muted">{c.note}</span></span>
                  </li>
                );
              })}
            </ol>
          )}
          <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-xs text-muted">{answer.sql}</pre>
        </div>
      )}
      {pinError && <Alert>{pinError}</Alert>}

      <footer className="flex flex-wrap items-center gap-2">
        <Button variant="ghost" onClick={() => setShowHow(!showHow)} aria-expanded={showHow}>
          {showHow ? "Hide details" : "How was this calculated?"}
        </Button>
        <span className="ml-auto text-xs text-muted tabular-nums">
          {answer.checks?.length ? `Checked by ${new Set(answer.checks.filter((c) => c.status === "passed").map((c) => c.agent)).size} agents · ` : ""}{answer.seconds}s
        </span>
      </footer>
    </article>
  );
}
