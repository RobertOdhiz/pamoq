"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Alert, Button } from "@/components/ui";
import { api } from "@/lib/api";

export function IssueActions({ reference }: { reference: string }) {
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  async function report() {
    setBusy(true);
    try {
      await api("/diagnostics/report", { method: "POST", body: JSON.stringify({ reference }) });
      setStatus("Issue reported.");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not report this issue.");
    } finally { setBusy(false); }
  }
  async function copy() {
    try { await navigator.clipboard.writeText(reference); setStatus("Reference copied."); }
    catch { setStatus("Copy failed. Select the reference to copy it."); }
  }
  return <div className="flex flex-wrap items-center gap-2">
    <Button type="button" variant="secondary" onClick={() => void copy()}>Copy reference</Button>
    <Button type="button" variant="secondary" disabled={busy} onClick={() => void report()}>{busy ? "Sending…" : "Report issue"}</Button>
    {status && <span role="status" className="text-xs text-muted">{status}</span>}
  </div>;
}

export function IncidentView({ token }: { token: string }) {
  const [incident, setIncident] = useState<{reference:string;events:Array<Record<string,unknown>>}|null>(null);
  const [error, setError] = useState("");
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState("");
  useEffect(() => { void api<typeof incident>(`/diagnostics/issue/${token}`).then(setIncident).catch(e => setError(e.message)); }, [token]);
  async function askIncident(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAsking(true); setAskError(""); setAnswer("");
    try {
      const result = await api<{answer:string}>(`/diagnostics/issue/${token}/ask`, {
        method: "POST", body: JSON.stringify({ question }),
      });
      setAnswer(result.answer);
    } catch (e) { setAskError(e instanceof Error ? e.message : "Could not analyze this incident."); }
    finally { setAsking(false); }
  }
  if (error) return <Alert>{error}</Alert>;
  if (!incident) return <p role="status">Loading incident…</p>;
  return <article className="space-y-5 rounded-xl border border-line bg-surface p-5">
    <h1 className="text-2xl font-semibold">Issue details</h1>
    <p className="text-sm text-muted">Private, read-only incident view. This link expires after seven days.</p>
    <p className="break-all text-sm text-muted">Reference <code>{incident.reference}</code></p>
    <section className="space-y-3 border-t border-line pt-4">
      <h2 className="font-semibold">Ask about this incident</h2>
      <p className="text-sm text-muted">AI will use only the diagnostic events shown below. It cannot take actions.</p>
      <form className="space-y-2" onSubmit={askIncident}>
        <textarea required minLength={3} maxLength={1000} value={question} onChange={e => setQuestion(e.target.value)}
          placeholder="What is the most likely cause of this error?" className="min-h-24 w-full rounded-lg border border-line bg-background p-3 text-sm" />
        <Button type="submit" disabled={asking || question.trim().length < 3}>{asking ? "Analyzing…" : "Ask about incident"}</Button>
      </form>
      {askError && <Alert>{askError}</Alert>}
      {answer && <div className="whitespace-pre-wrap rounded-lg bg-background p-3 text-sm" aria-live="polite">{answer}</div>}
    </section>
    {incident.events.map((event,index)=><section key={index} className="border-t border-line pt-4 text-sm">
      <p className="font-medium">{String(event.level)} · {String(event.category)} · {String(event.event)}</p>
      <p className="mt-1 text-muted">{String(event.created_at)} {event.operation ? `· ${String(event.operation)}` : ""}</p>
      {event.details != null && <pre className="mt-3 overflow-auto whitespace-pre-wrap rounded-lg bg-background p-3 text-xs">{JSON.stringify(event.details,null,2)}</pre>}
    </section>)}
  </article>;
}
