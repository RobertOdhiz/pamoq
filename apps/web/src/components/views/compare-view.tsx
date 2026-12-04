"use client";

import { ArrowLeftRight, Check, Plus, RefreshCw, Trash2, TriangleAlert, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type Answer, type CompareItem, type Dataset, type DatasetLink } from "@/lib/api";
import { AnswerCard, AskPanel } from "@/components/ask-panel";
import { DashboardGrid } from "@/components/dashboard-grid";
import { PageHeader, Section } from "@/components/page-header";
import { Alert, Badge, Button, Card, LoadingCards, Spinner } from "@/components/ui";

const STARTERS = [
  "Compare total sales by month across my datasets",
  "Which dataset has the most records?",
];

// Working across datasets: one place to ask, see links, compare side by side and keep the results.
export function CompareView() {
  const [datasets, setDatasets] = useState<Dataset[] | null>(null);
  const [links, setLinks] = useState<DatasetLink[] | null>(null);
  const [pinVersion, setPinVersion] = useState(0);

  const loadLinks = useCallback(() => api<DatasetLink[]>("/links").then(setLinks).catch(() => setLinks([])), []);
  useEffect(() => {
    api<Dataset[]>("/datasets").then((d) => setDatasets(d.filter((x) => x.status === "ready"))).catch(() => setDatasets([]));
    loadLinks();
  }, [loadLinks]);

  // Honour /app/compare#links once the sections exist
  useEffect(() => {
    const id = window.location.hash.slice(1);
    if (datasets && id) document.getElementById(id)?.scrollIntoView({ block: "start" });
  }, [datasets]);

  if (!datasets) return <div className="flex flex-col gap-8"><PageHeader title="Compare" /><LoadingCards count={3} label="Loading your data" /></div>;

  if (datasets.length < 2) return (
    <div className="flex flex-col gap-8">
      <PageHeader title="Compare" description="Relate and compare your datasets." />
      <Card className="flex flex-col items-start gap-3">
        <p>Comparing needs at least two datasets. You have {datasets.length}.</p>
        <Link href="/app/new" className="font-medium text-accent hover:underline">Add more data</Link>
      </Card>
    </div>
  );

  return (
    <div className="flex flex-col gap-10">
      <PageHeader title="Compare"
        description="Ask questions that span your datasets, see how they connect, and put them side by side." />

      <AskPanel label="Ask across all your data" placeholder="e.g. Which branch's orders were delivered late most often?"
        starters={STARTERS} onPinned={() => setPinVersion((v) => v + 1)} />

      <Section id="combined" title="Combined dashboard" description="Answers and comparisons you pinned. Numbers refresh every time you open it.">
        <DashboardGrid endpoint="/across/dashboard" layoutEndpoint="/across/layout" version={pinVersion}
          empty={<p className="text-sm text-muted">Nothing pinned yet. Pin an answer or a comparison and it appears here.</p>} />
      </Section>

      <Section id="links" title="How your data connects"
        description="pamoq looks for values your datasets share. Confirm the links that are real; questions only join datasets on confirmed links.">
        <LinksPanel links={links} onChange={loadLinks} />
      </Section>

      <Section id="side-by-side" title="Compare side by side"
        description="Each dataset is totalled on its own, then shown together. Nothing is joined, so nothing is double counted.">
        <CompareBuilder datasets={datasets} links={links ?? []} onPinned={() => setPinVersion((v) => v + 1)} />
      </Section>
    </div>
  );
}

// --- Links -----------------------------------------------------------------------------------------

function LinksPanel({ links, onChange }: { links: DatasetLink[] | null; onChange: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [found, setFound] = useState<number | null>(null);

  async function detect() {
    setBusy(true); setError(null);
    try {
      const r = await api<{ found: number }>("/links/detect", { method: "POST" });
      setFound(r.found);
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't look for links");
    } finally {
      setBusy(false);
    }
  }

  async function decide(l: DatasetLink, status: DatasetLink["status"]) {
    await api(`/links/${l.id}`, { method: "POST", body: JSON.stringify({ status }) }).catch(() => {});
    onChange();
  }

  if (!links) return <LoadingCards count={2} label="Loading links" />;
  const suggested = links.filter((l) => l.status === "suggested");
  const confirmed = links.filter((l) => l.status === "confirmed");
  const rejected = links.filter((l) => l.status === "rejected");

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="secondary" onClick={detect} disabled={busy}>
          {busy ? <><Spinner /> Comparing values…</> : <><RefreshCw className="h-4 w-4" aria-hidden /> Look for links again</>}
        </Button>
        <span className="text-sm text-muted" aria-live="polite">
          {busy ? "This reads every dataset and can take up to a minute." : found !== null ? `${found} possible link${found === 1 ? "" : "s"} found.` : "pamoq also looks each time new data arrives."}
        </span>
      </div>
      {error && <Alert>{error}</Alert>}

      {links.length === 0 && <p className="text-sm text-muted">No links found yet. Datasets link when they share values, like the same order numbers or the same branch names.</p>}

      {suggested.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="text-sm font-medium">Suggested <span className="font-normal text-muted">· confirm the ones that are right</span></h3>
          <ul className="flex flex-col gap-2">
            {suggested.map((l) => (
              <LinkRow key={l.id} link={l} actions={<>
                <Button variant="secondary" className="px-3 py-1.5 text-sm" onClick={() => decide(l, "confirmed")}><Check className="h-4 w-4" aria-hidden /> Confirm</Button>
                <Button variant="ghost" className="px-3 py-1.5 text-sm" onClick={() => decide(l, "rejected")}>Not related</Button>
              </>} />
            ))}
          </ul>
        </div>
      )}

      {confirmed.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="text-sm font-medium">Confirmed</h3>
          <ul className="flex flex-col gap-2">
            {confirmed.map((l) => (
              <LinkRow key={l.id} link={l} actions={
                <Button variant="ghost" className="px-3 py-1.5 text-sm" onClick={() => decide(l, "suggested")}>Undo</Button>} />
            ))}
          </ul>
        </div>
      )}

      {rejected.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted hover:text-foreground">{rejected.length} marked not related</summary>
          <ul className="mt-2 flex flex-col gap-2">
            {rejected.map((l) => (
              <LinkRow key={l.id} link={l} actions={
                <Button variant="ghost" className="px-3 py-1.5 text-sm" onClick={() => decide(l, "suggested")}>Undo</Button>} />
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function LinkRow({ link: l, actions }: { link: DatasetLink; actions: React.ReactNode }) {
  return (
    <li className="flex flex-col gap-3 rounded-xl border border-line bg-surface p-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex min-w-0 flex-col gap-1.5">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          <Link href={`/app/datasets/${l.left.dataset_id}`} className="font-medium hover:text-accent hover:underline">{l.left.dataset}</Link>
          <span className="text-muted">{l.left.label}</span>
          <ArrowLeftRight className="h-4 w-4 text-muted" aria-label="links to" />
          <Link href={`/app/datasets/${l.right.dataset_id}`} className="font-medium hover:text-accent hover:underline">{l.right.dataset}</Link>
          <span className="text-muted">{l.right.label}</span>
          <Badge tone={l.kind === "key" ? "accent" : "neutral"}>{l.kind === "key" ? "Same records" : "Same groups"}</Badge>
        </p>
        <p className="text-sm text-muted">{l.description}</p>
        <p className="text-xs text-muted tabular-nums">
          {l.matched.toLocaleString()} values match ({Math.round(l.match_pct * 100)}%){l.normalise === "digits" ? " · compared by their digits" : ""}
        </p>
        {!l.plausible && (
          <p className="flex items-center gap-1.5 text-xs text-warn">
            <TriangleAlert className="h-3.5 w-3.5" aria-hidden /> pamoq&apos;s AI thinks this may be a coincidence.
          </p>
        )}
      </div>
      <div className="flex shrink-0 gap-1">{actions}</div>
    </li>
  );
}

// --- Side-by-side builder ----------------------------------------------------------------------------

type By = "month" | "category" | "total";
const numberCols = (d?: Dataset) => (d?.columns ?? []).filter((c) => c.type === "integer" || c.type === "decimal");
const dateCols = (d?: Dataset) => (d?.columns ?? []).filter((c) => c.type === "date" || c.type === "timestamp");
const textCols = (d?: Dataset) => (d?.columns ?? []).filter((c) => c.type === "text");

const MONEY = /sales|revenue|amount|price|income|value|paid|spend|cost|kes|usd|ngn|zar|ghs|ugx|tzs/i;

// Same rule as the server: money compares with money; other measures only with themselves
function measureKind(it: CompareItem, d?: Dataset): string {
  if (!it.measure || it.agg === "count") return "rows";
  const label = d?.columns.find((c) => c.name === it.measure)?.label ?? it.measure;
  const text = `${it.measure} ${label}`;
  const currency = (text.match(/\b(kes|ksh|usd|ngn|zar|ghs|ugx|tzs|rwf|eur|gbp)\b|_(kes|usd|ngn|zar|ghs|ugx|tzs)\b/i) ?? [])
    .slice(1).find(Boolean)?.toLowerCase().replace("ksh", "kes") ?? "";
  return (it.agg === "avg" ? "avg:" : "") + (MONEY.test(text) ? `money:${currency}` : label.toLowerCase());
}

function differentMeasures(kinds: string[]): boolean {
  const named = new Set(kinds.filter((k) => k.includes("money:")).map((k) => k.split("money:")[1]).filter(Boolean));
  const unified = named.size <= 1 ? kinds.map((k) => k.replace(/money:\w*/, "money")) : kinds;
  return new Set(unified).size > 1;
}

function defaults(d: Dataset | undefined, prev?: CompareItem): CompareItem {
  const roles = new Map((d?.analysis?.columns ?? []).map((c) => [c.name, c.role]));
  const measures = numberCols(d).filter((c) => roles.get(c.name) === "measure" || !roles.size);
  // Money first, so two datasets start out comparing like with like
  const money = /sales|revenue|amount|total|price|value|kes|usd|paid|income/i;
  const measure = (measures.find((c) => money.test(`${c.name} ${c.label}`)) ?? measures[0])?.name ?? null;
  return {
    dataset_id: d?.id ?? "",
    measure, agg: measure ? "sum" : "count",
    date_column: dateCols(d)[0]?.name ?? null,
    category_column: prev?.category_column ?? textCols(d).find((c) => roles.get(c.name) === "category")?.name ?? null,
  };
}

function CompareBuilder({ datasets, links, onPinned }: { datasets: Dataset[]; links: DatasetLink[]; onPinned: () => void }) {
  const byId = useMemo(() => new Map(datasets.map((d) => [d.id, d])), [datasets]);
  // Start with something that works: two datasets with dates (and amounts) by month, else totals
  const dated = useMemo(() => datasets.filter((d) => dateCols(d).length)
    .sort((a, b) => Number(numberCols(b).length > 0) - Number(numberCols(a).length > 0)), [datasets]);
  const [by, setBy] = useState<By>(() => (dated.length >= 2 ? "month" : "total"));
  const [items, setItems] = useState<CompareItem[]>(() =>
    (dated.length >= 2 ? dated : datasets).slice(0, 2).map((d) => defaults(d)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Answer | null>(null);

  // Grouping by a shared column: prefill from a link between the chosen datasets
  const sharedFor = useCallback((a: string, b: string) => links.find((l) => l.status !== "rejected" &&
    ((l.left.dataset_id === a && l.right.dataset_id === b) || (l.left.dataset_id === b && l.right.dataset_id === a))), [links]);

  function update(i: number, patch: Partial<CompareItem>) {
    setItems((list) => list.map((it, j) => (j === i ? { ...it, ...patch } : it)));
  }

  function chooseDataset(i: number, id: string) {
    const d = byId.get(id);
    const next = defaults(d);
    const first = items[0];
    if (i > 0 && first) {
      const l = sharedFor(first.dataset_id, id);
      if (l) next.category_column = l.left.dataset_id === id ? l.left.column : l.right.column;
    }
    setItems((list) => list.map((it, j) => (j === i ? next : it)));
  }

  async function run() {
    setBusy(true); setError(null);
    try {
      setResult(await api<Answer>("/across/compare", { method: "POST", body: JSON.stringify({ by, items }) }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't compare");
    } finally {
      setBusy(false);
    }
  }

  const select = "w-full rounded-lg border border-line bg-background px-2.5 py-2 text-sm";
  const unused = datasets.filter((d) => !items.some((it) => it.dataset_id === d.id));

  return (
    <div className="flex flex-col gap-4">
      <div role="radiogroup" aria-label="Compare by" className="flex flex-wrap gap-1.5">
        {([["month", "By month"], ["category", "By a shared column"], ["total", "Totals only"]] as const).map(([v, label]) => (
          <button key={v} type="button" role="radio" aria-checked={by === v} onClick={() => setBy(v)}
            className={`rounded-full border px-3 py-1 text-sm ${by === v ? "border-accent bg-accent/10 font-medium" : "border-line text-muted hover:text-foreground"}`}>
            {label}
          </button>
        ))}
      </div>

      <ul className="flex flex-col gap-2">
        {items.map((it, i) => {
          const d = byId.get(it.dataset_id);
          return (
            <li key={i} className="grid gap-2 rounded-xl border border-line bg-surface p-3 sm:grid-cols-[1.3fr_1.3fr_1fr_1.2fr_auto] sm:items-end">
              <label className="flex flex-col gap-1 text-xs text-muted">Dataset
                <select className={select} value={it.dataset_id} onChange={(e) => chooseDataset(i, e.target.value)}>
                  {datasets.filter((x) => x.id === it.dataset_id || !items.some((o) => o.dataset_id === x.id)).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-xs text-muted">Measure
                <select className={select} value={it.measure ?? ""} onChange={(e) => update(i, { measure: e.target.value || null, agg: e.target.value ? (it.agg === "count" ? "sum" : it.agg) : "count" })}>
                  <option value="">Number of rows</option>
                  {numberCols(d).map((c) => <option key={c.name} value={c.name}>{c.label}</option>)}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-xs text-muted">As
                <select className={select} value={it.agg} disabled={!it.measure} onChange={(e) => update(i, { agg: e.target.value as CompareItem["agg"] })}>
                  {it.measure ? <><option value="sum">Total</option><option value="avg">Average</option></> : <option value="count">Count</option>}
                </select>
              </label>
              {by === "month" ? (
                <label className="flex flex-col gap-1 text-xs text-muted">Date column
                  <select className={select} value={it.date_column ?? ""} onChange={(e) => update(i, { date_column: e.target.value || null })}>
                    {dateCols(d).length === 0 && <option value="">No dates in this dataset</option>}
                    {dateCols(d).map((c) => <option key={c.name} value={c.name}>{c.label}</option>)}
                  </select>
                </label>
              ) : by === "category" ? (
                <label className="flex flex-col gap-1 text-xs text-muted">Group by
                  <select className={select} value={it.category_column ?? ""} onChange={(e) => update(i, { category_column: e.target.value || null })}>
                    <option value="">Choose a column</option>
                    {textCols(d).map((c) => <option key={c.name} value={c.name}>{c.label}</option>)}
                  </select>
                </label>
              ) : <span className="hidden sm:block" />}
              <Button variant="ghost" className="px-2.5 py-2" disabled={items.length <= 2}
                onClick={() => setItems((list) => list.filter((_, j) => j !== i))} aria-label={`Remove ${d?.name ?? "dataset"} from the comparison`}>
                <Trash2 className="h-4 w-4" aria-hidden />
              </Button>
            </li>
          );
        })}
      </ul>

      {by !== "total" && differentMeasures(items.map((it) => measureKind(it, byId.get(it.dataset_id)))) && (
        <p className="text-sm text-muted">These measure different things, so each dataset will be shown as its share of its own total.</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={run} disabled={busy}>{busy ? <><Spinner /> Comparing…</> : "Compare"}</Button>
        {items.length < 6 && unused.length > 0 && (
          <Button variant="ghost" onClick={() => setItems((list) => [...list, defaults(unused[0], list[0])])}>
            <Plus className="h-4 w-4" aria-hidden /> Add a dataset
          </Button>
        )}
      </div>
      {error && <Alert>{error}</Alert>}
      {result && (
        <div className="flex flex-col gap-2">
          <div className="flex justify-end">
            <button type="button" onClick={() => setResult(null)} className="flex items-center gap-1 text-sm text-muted hover:text-foreground">
              <X className="h-4 w-4" aria-hidden /> Clear
            </button>
          </div>
          <AnswerCard key={result.id} answer={result} onPinned={(p) => { setResult({ ...result, pinned: p }); onPinned(); }} />
        </div>
      )}
    </div>
  );
}
