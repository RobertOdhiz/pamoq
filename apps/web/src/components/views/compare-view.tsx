"use client";

import { ArrowLeftRight, Check, Eye, Layers3, Plus, RefreshCw, Trash2, TriangleAlert, WandSparkles, X } from "lucide-react";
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
    api<Dataset[]>("/datasets").then((all) => {
      const ready = all.filter((x) => x.status === "ready");
      const warehouse = ready.filter((x) => x.source !== "live");
      const live = ready.filter((x) => x.source === "live");
      setDatasets(warehouse.length ? warehouse : live.length ? live.filter((x) => x.connection_id === live[0].connection_id) : []);
    }).catch(() => setDatasets([]));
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

      <AskPanel sqlDatasetId={datasets[0]?.id} label="Ask across all your data" placeholder="e.g. Which branch's orders were delivered late most often?"
        starters={STARTERS} onPinned={() => setPinVersion((v) => v + 1)} />

      <Section id="combined" title="Combined dashboard" description="Answers and comparisons you pinned. Numbers refresh every time you open it.">
        <DashboardGrid endpoint="/across/dashboard" layoutEndpoint="/across/layout" version={pinVersion}
          empty={<p className="text-sm text-muted">Nothing pinned yet. Pin an answer or a comparison and it appears here.</p>} />
      </Section>

      <Section id="links" title="How your data connects"
        description="pamoq looks for values your datasets share. Confirm the links that are real; questions only join datasets on confirmed links.">
        <LinksPanel links={links} onChange={loadLinks} />
      </Section>

      <Section id="merge" title="Merge tables" description="Append compatible tables into a live, read-only table on your combined dashboard. Review every mapping before saving.">
        <MergeBuilder datasets={datasets} onPinned={() => setPinVersion((v) => v + 1)} />
      </Section>

      <Section id="side-by-side" title="Compare side by side"
        description="Each dataset is totalled on its own, then shown together. Nothing is joined, so nothing is double counted.">
        <CompareBuilder datasets={datasets} links={links ?? []} onPinned={() => setPinVersion((v) => v + 1)} />
      </Section>
    </div>
  );
}

type MergeField = {
  name: string; label: string; mappings: Record<string, string | null>;
  transforms?: Record<string, "identity" | "country_code_to_name">;
  value_maps?: Record<string, Record<string, string>>;
  confidence?: string; reason?: string;
};
type MergePlan = {
  datasets: { id: string; name: string; columns: Dataset["columns"] }[];
  fields: MergeField[]; table_pairs: { left: string; right: string; reason: string }[];
  note: string; conflicts: string[]; country_samples: Record<string, string[]>;
};
type MergePreview = { columns: { name: string; kind: string }[]; rows: (string | number | null)[][]; row_count: number; warnings: string[] };

function MergeBuilder({ datasets, onPinned }: { datasets: Dataset[]; onPinned: () => void }) {
  const [selected, setSelected] = useState<string[]>(() => {
    const first = datasets[0];
    if (!first) return [];
    const sourceKey = (d: Dataset) => d.source === "live" ? `live:${d.connection_id}` : "warehouse";
    return datasets.filter((d) => sourceKey(d) === sourceKey(first)).slice(0, 2).map((d) => d.id);
  });
  const [plan, setPlan] = useState<MergePlan | null>(null);
  const [fields, setFields] = useState<MergeField[]>([]);
  const [preview, setPreview] = useState<MergePreview | null>(null);
  const [busy, setBusy] = useState<"suggest" | "preview" | "save" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const selectedDatasets = datasets.filter((d) => selected.includes(d.id));
  const selectedSource = selectedDatasets[0] ? (selectedDatasets[0].source === "live" ? `live:${selectedDatasets[0].connection_id}` : "warehouse") : null;
  const sourceKey = (d: Dataset) => d.source === "live" ? `live:${d.connection_id}` : "warehouse";

  function choose(id: string) {
    setSelected((current) => {
      const next = current.includes(id) ? current.filter((x) => x !== id) : [...current, id];
      return next.length <= 6 ? next : current;
    });
    setPlan(null); setFields([]); setPreview(null);
  }
  async function suggest() {
    setBusy("suggest"); setError(null); setSaved(false); setPreview(null);
    try {
      const value = await api<MergePlan>("/merges/suggest", { method: "POST", body: JSON.stringify({ dataset_ids: selected }) });
      setPlan(value); setFields(value.fields);
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't suggest a merge"); }
    finally { setBusy(null); }
  }
  function updateField(i: number, patch: Partial<MergeField>) {
    setFields((current) => current.map((f, n) => n === i ? { ...f, ...patch } : f));
    setPreview(null);
  }
  function payload() { return { dataset_ids: selected, fields: fields.map((f) => ({ ...f, transforms: f.transforms ?? {}, value_maps: f.value_maps ?? {} })) }; }
  async function previewMerge() {
    setBusy("preview"); setError(null);
    try { setPreview(await api<MergePreview>("/merges/preview", { method: "POST", body: JSON.stringify(payload()) })); }
    catch (e) { setError(e instanceof Error ? e.message : "Couldn't preview this merge"); }
    finally { setBusy(null); }
  }
  async function saveMerge() {
    setBusy("save"); setError(null);
    try {
      await api("/merges/save", { method: "POST", body: JSON.stringify(payload()) });
      onPinned(); setError(null); setSaved(true); setPreview(null); setPlan(null); setFields([]);
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't add the merged table"); }
    finally { setBusy(null); }
  }
  const select = "w-full rounded-lg border border-line bg-background px-2.5 py-2 text-sm";
  return (
    <div className="flex flex-col gap-5">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {datasets.map((d) => (
          <label key={d.id} className={`flex cursor-pointer items-start gap-3 rounded-xl border p-4 transition ${selected.includes(d.id) ? "border-accent bg-accent/5" : "border-line bg-surface hover:border-accent/50"}`}>
          <input type="checkbox" checked={selected.includes(d.id)} onChange={() => choose(d.id)} disabled={(!selected.includes(d.id) && selected.length >= 6) || (!!selectedSource && sourceKey(d) !== selectedSource)} className="mt-1 accent-[var(--accent)]" />
            <span className="min-w-0"><span className="block font-medium">{d.name}</span><span className="mt-1 block text-xs text-muted">{d.columns.length} columns · {d.source === "live" ? "live source" : "workspace data"}</span></span>
          </label>
        ))}
      </div>
      {selectedDatasets.length > 0 && <p className="text-xs text-muted">Choose 2–6 tables from the same source. Rows are read from their current source; pamoq does not copy them.</p>}
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={suggest} disabled={busy !== null || selected.length < 2}><WandSparkles className="h-4 w-4" aria-hidden />{busy === "suggest" ? "Finding compatible tables…" : "Suggest a merge"}</Button>
        {plan && <span className="text-sm text-muted">{plan.note}</span>}
      </div>
      {error && <Alert>{error}</Alert>}
      {saved && <p role="status" className="rounded-lg border border-accent/20 bg-accent/5 px-4 py-3 text-sm">Merged table added to the Combined dashboard.</p>}
      {plan && <>
        {plan.table_pairs.length > 0 && <div className="rounded-xl border border-accent/20 bg-accent/5 p-4">
          <h3 className="flex items-center gap-2 text-sm font-semibold"><Layers3 className="h-4 w-4" aria-hidden />Model table suggestions</h3>
          <ul className="mt-2 flex flex-col gap-1 text-sm text-muted">{plan.table_pairs.map((p, i) => <li key={i}>{plan.datasets.find((d) => d.id === p.left)?.name} + {plan.datasets.find((d) => d.id === p.right)?.name}: {p.reason}</li>)}</ul>
        </div>}
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-end justify-between gap-3"><div><h3 className="font-semibold">Output columns</h3><p className="text-sm text-muted">Matching columns are suggested together. Choose the source field for each table; leave it blank to output an empty value.</p></div><Button variant="secondary" onClick={() => { setFields((list) => [...list, { name: `field_${list.length + 1}`, label: `Field ${list.length + 1}`, mappings: Object.fromEntries(selected.map((id) => [id, null])) }]); setPreview(null); }}><Plus className="h-4 w-4" aria-hidden />Add output column</Button></div>
          {fields.map((field, index) => <div key={`${field.name}-${index}`} className="flex flex-col gap-3 rounded-xl border border-line bg-surface p-4">
            <div className="grid gap-3 sm:grid-cols-[1fr_1fr]">
              <label className="flex flex-col gap-1 text-xs text-muted">Output label<input className={select} value={field.label} onChange={(e) => updateField(index, { label: e.target.value })} /></label>
              <label className="flex flex-col gap-1 text-xs text-muted">Output column name<input className={select} value={field.name} onChange={(e) => updateField(index, { name: e.target.value })} /></label>
            </div>
            {field.reason && <p className="text-xs text-muted">{field.reason} {field.confidence === "review" && <span className="text-warn">Review mapping</span>}</p>}
            <div className="grid gap-3 md:grid-cols-2">
              {selectedDatasets.map((d) => {
                const current = field.mappings[d.id] ?? "";
                const transform = field.transforms?.[d.id] ?? "identity";
                const samples = plan.country_samples[d.id] ?? [];
                const codeLike = /code|iso/i.test(field.label) || /code|iso/i.test(current) ||
                  (samples.length > 0 && samples.every((value) => /^[a-z]{2,3}$/i.test(value.trim())));
                return <div key={d.id} className="flex flex-col gap-2 rounded-lg border border-line/70 p-3">
                  <label className="flex flex-col gap-1 text-xs text-muted">{d.name}<select className={select} value={current} onChange={(e) => updateField(index, { mappings: { ...field.mappings, [d.id]: e.target.value || null } })}>
                    <option value="">No source column</option>{d.columns.map((c) => <option key={c.name} value={c.name}>{c.label} · {c.type}</option>)}
                  </select></label>
                  {current && codeLike && <label className="flex flex-col gap-1 text-xs text-muted">Normalize values<select className={select} value={transform} onChange={(e) => updateField(index, { transforms: { ...field.transforms, [d.id]: e.target.value as "identity" | "country_code_to_name" } })}>
                    <option value="identity">Keep as provided</option><option value="country_code_to_name">Country code → name</option>
                  </select></label>}
                  {current && codeLike && transform === "country_code_to_name" && <div className="flex flex-col gap-2 text-xs text-muted"><span>Map observed codes to country names. Unmapped values stay unchanged.</span>
                    {(plan.country_samples[d.id] ?? []).slice(0, 20).map((code) => <label key={code} className="grid grid-cols-[4rem_1fr] items-center gap-2"><code className="rounded bg-background px-2 py-1 font-mono">{code}</code><input className={select} placeholder="Country name" value={field.value_maps?.[d.id]?.[code.toLowerCase()] ?? ""} onChange={(e) => updateField(index, { value_maps: { ...field.value_maps, [d.id]: { ...field.value_maps?.[d.id], [code.toLowerCase()]: e.target.value } } })} /></label>)}
                    {(plan.country_samples[d.id] ?? []).length === 0 && <span>No sample codes were available; values will remain as provided.</span>}
                  </div>}
                </div>;
              })}
            </div>
          </div>)}
          {fields.length === 0 && <p className="rounded-xl border border-dashed border-line p-5 text-sm text-muted">No shared fields found yet. Add output columns and select which source columns belong in each one.</p>}
          {plan.conflicts.length > 0 && <div className="rounded-xl border border-warn/30 bg-warn/5 p-4"><h3 className="flex items-center gap-2 text-sm font-semibold"><TriangleAlert className="h-4 w-4" aria-hidden />Review before merging</h3><ul className="mt-2 list-disc pl-5 text-sm text-muted">{plan.conflicts.map((c) => <li key={c}>{c}</li>)}</ul></div>}
          <div className="flex flex-wrap gap-2"><Button variant="secondary" onClick={previewMerge} disabled={busy !== null || fields.length === 0}><Eye className="h-4 w-4" aria-hidden />{busy === "preview" ? "Building preview…" : "Preview merged rows"}</Button>
            {preview && <Button onClick={saveMerge} disabled={busy !== null}>{busy === "save" ? "Adding…" : "Add merged table to dashboard"}</Button>}</div>
        </div>
      </>}
      {preview && <div className="overflow-hidden rounded-xl border border-line bg-surface">
        <div className="border-b border-line p-4"><h3 className="font-semibold">Preview · {preview.row_count} sample rows</h3><p className="text-xs text-muted">The preview is limited to 50 rows. The dashboard card refreshes from the sources.</p><ul className="mt-2 list-disc pl-5 text-sm text-warn">{preview.warnings.map((w) => <li key={w}>{w}</li>)}</ul></div>
        <div className="overflow-x-auto"><table className="min-w-full text-left text-xs"><thead><tr>{preview.columns.map((c) => <th key={c.name} className="whitespace-nowrap px-3 py-2 font-semibold">{c.name}</th>)}</tr></thead><tbody>{preview.rows.slice(0, 12).map((row, i) => <tr key={i} className="border-t border-line/70">{row.map((value, j) => <td key={j} className="max-w-56 truncate px-3 py-2">{value == null ? "—" : String(value)}</td>)}</tr>)}</tbody></table></div>
      </div>}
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
