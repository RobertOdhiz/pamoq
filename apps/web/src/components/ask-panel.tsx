"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, type Answer } from "@/lib/api";
import { AnswerChart, DataTable } from "@/components/answer-chart";
import { Alert, Button, Spinner } from "@/components/ui";

const THINKING = ["Reading your columns…", "Writing a query…", "Checking the answer…", "Almost there…"];

export function AskPanel({ datasetId, onPinned }: { datasetId: string; onPinned: () => void }) {
  const [question, setQuestion] = useState("");
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [answers, setAnswers] = useState<Answer[]>([]);
  const [history, setHistory] = useState<Answer[]>([]);
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api<string[]>(`/datasets/${datasetId}/suggestions`).then(setSuggestions).catch(() => {});
    api<Answer[]>(`/datasets/${datasetId}/questions`).then(setHistory).catch(() => {});
  }, [datasetId]);

  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => setStep((s) => Math.min(s + 1, THINKING.length - 1)), 2500);
    return () => clearInterval(t);
  }, [busy]);

  async function ask(q: string) {
    const text = q.trim();
    if (text.length < 3 || busy) return;
    setQuestion(text);
    setStep(0);
    setBusy(true);
    setError(null);
    try {
      const a = await api<Answer>(`/datasets/${datasetId}/ask`, {
        method: "POST",
        body: JSON.stringify({ question: text }),
      });
      setAnswers((prev) => [a, ...prev]);
      setHistory((prev) => [a, ...prev.filter((h) => h.id !== a.id)]);
      setQuestion("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setBusy(false);
      input.current?.focus();
    }
  }

  async function reopen(h: Answer) {
    if (answers.some((a) => a.id === h.id)) return;
    try {
      const a = await api<Answer>(`/questions/${h.id}`);
      setAnswers((prev) => [a, ...prev]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load that answer");
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    ask(question);
  }

  function markPinned(id: string) {
    const upd = (list: Answer[]) => list.map((a) => (a.id === id ? { ...a, pinned: true } : a));
    setAnswers(upd);
    setHistory(upd);
    onPinned();
  }

  const earlier = history.filter((h) => !answers.some((a) => a.id === h.id)).slice(0, 6);

  return (
    <section className="flex flex-col gap-4" aria-label="Ask a question">
      <form onSubmit={onSubmit} className="flex flex-col gap-3 rounded-xl border border-line bg-surface p-4">
        <label htmlFor="ask" className="font-medium">Ask a question about this data</label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            id="ask"
            ref={input}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="e.g. Which region sold the most last quarter?"
            maxLength={500}
            disabled={busy}
            className="min-w-0 flex-1 rounded-lg border border-line bg-background px-3 py-2.5 text-base outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
          />
          <Button type="submit" disabled={busy || question.trim().length < 3}>
            {busy ? <><Spinner /> {THINKING[step]}</> : "Ask"}
          </Button>
        </div>
        {!busy && answers.length === 0 && suggestions.length > 0 && (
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
        {error && <Alert>{error}</Alert>}
      </form>

      {answers.map((a) => <AnswerCard key={a.id} answer={a} onPinned={() => markPinned(a.id)} />)}

      {earlier.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="text-sm font-medium text-muted">Earlier questions</h3>
          <ul className="flex flex-wrap gap-2">
            {earlier.map((h) => (
              <li key={h.id}>
                <button type="button" onClick={() => reopen(h)}
                  className="rounded-lg border border-line bg-surface px-3 py-1.5 text-left text-sm hover:border-accent/60">
                  {h.question}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function AnswerCard({ answer, onPinned }: { answer: Answer; onPinned: () => void }) {
  const [view, setView] = useState<"chart" | "table">(answer.chart === "table" ? "table" : "chart");
  const [showHow, setShowHow] = useState(false);
  const [pinning, setPinning] = useState(false);
  const [pinError, setPinError] = useState<string | null>(null);
  const rows = answer.rows ?? [];

  async function pin() {
    setPinning(true);
    setPinError(null);
    try {
      await api(`/questions/${answer.id}/pin`, { method: "POST" });
      onPinned();
    } catch (e) {
      setPinError(e instanceof Error ? e.message : "Could not pin");
    } finally {
      setPinning(false);
    }
  }

  return (
    <article className="flex flex-col gap-4 rounded-xl border border-line bg-surface p-4 sm:p-5">
      <header className="flex flex-col gap-1">
        <p className="text-sm text-muted">{answer.question}</p>
        <h3 className="text-lg font-semibold leading-snug">{answer.summary}</h3>
      </header>

      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-3">
          <p className="text-sm font-medium">{answer.title}</p>
          {answer.chart !== "table" && rows.length > 0 && (
            <div className="flex rounded-lg border border-line p-0.5 text-xs" role="tablist" aria-label="View">
              {(["chart", "table"] as const).map((v) => (
                <button key={v} type="button" role="tab" aria-selected={view === v} onClick={() => setView(v)}
                  className={`rounded-md px-2.5 py-1 capitalize ${view === v ? "bg-background font-medium" : "text-muted"}`}>
                  {v}
                </button>
              ))}
            </div>
          )}
        </div>
        {view === "chart"
          ? <AnswerChart chart={answer.chart} columns={answer.columns} rows={rows} />
          : <DataTable columns={answer.columns} rows={rows} />}
      </div>

      {showHow && (
        <div className="flex flex-col gap-2 rounded-lg bg-background p-3 text-sm">
          <p>{answer.explanation}</p>
          <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-xs text-muted">{answer.sql}</pre>
        </div>
      )}
      {pinError && <Alert>{pinError}</Alert>}

      <footer className="flex flex-wrap items-center gap-2">
        {answer.pinned ? (
          <span className="text-sm font-medium text-ok">✓ On your dashboard</span>
        ) : (
          <Button variant="secondary" onClick={pin} disabled={pinning}>
            {pinning && <Spinner />} Pin to dashboard
          </Button>
        )}
        <Button variant="ghost" onClick={() => setShowHow(!showHow)} aria-expanded={showHow}>
          {showHow ? "Hide details" : "How was this calculated?"}
        </Button>
        <span className="ml-auto text-xs text-muted">{answer.seconds}s</span>
      </footer>
    </article>
  );
}
