"use client";

import { ArrowLeftRight, BarChart3, Check, ChevronDown, Eye, Layers3, List, MessageSquare, Network, Plus, RefreshCw, Rows3, TriangleAlert, WandSparkles, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type Answer, type CompareItem, type Dataset, type DatasetLink } from "@/lib/api";
import { AnswerCard, AskPanel } from "@/components/ask-panel";
import { DashboardGrid } from "@/components/dashboard-grid";
import { PageHeader } from "@/components/page-header";
import { Alert, Badge, Button, Card, LoadingCards, Spinner } from "@/components/ui";

const STARTERS = [
  "Compare total sales by month across my datasets",
  "Which dataset has the most records?",
];

function initialView(): "ask" | "links" | "compare" | "merge" {
  if (typeof window === "undefined") return "ask";
  const hash = window.location.hash.slice(1);
  if (hash === "links" || hash === "merge") return hash;
  return hash === "side-by-side" ? "compare" : "ask";
}

// Working across datasets: one place to ask, see links, compare side by side and keep the results.
export function CompareView() {
  const [datasets, setDatasets] = useState<Dataset[] | null>(null);
  const [links, setLinks] = useState<DatasetLink[] | null>(null);
  const [pinVersion, setPinVersion] = useState(0);
  const [view, setView] = useState<"ask" | "links" | "compare" | "merge">(initialView);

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
    if (!datasets || !id) return;
    if (["links", "side-by-side", "merge"].includes(id)) document.getElementById("compare-workspace")?.scrollIntoView({ block: "start" });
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

  const views = [
    { id: "ask" as const, label: "Ask", detail: "Questions across your data", icon: MessageSquare },
    { id: "links" as const, label: "Connections", detail: `${links?.length ?? 0} suggested links`, icon: Network },
    { id: "compare" as const, label: "Compare", detail: "Side-by-side totals", icon: BarChart3 },
    { id: "merge" as const, label: "Merge", detail: "Append compatible tables", icon: Layers3 },
  ];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Compare" description={`${datasets.length} datasets · ask, connect, compare, or merge in one focused view.`} />

      <section id="compare-workspace" className="scroll-mt-5 overflow-hidden rounded-2xl border border-line bg-surface">
        <nav aria-label="Compare tools" role="tablist" className="grid grid-cols-2 border-b border-line sm:grid-cols-4">
          {views.map((item) => {
            const Icon = item.icon;
            const active = view === item.id;
            return <button key={item.id} type="button" role="tab" aria-selected={active} aria-controls={`compare-panel-${item.id}`}
              onClick={() => setView(item.id)} className={`flex min-h-16 items-center gap-3 border-b-2 px-4 py-3 text-left transition sm:px-5 ${active ? "border-accent bg-accent/5" : "border-transparent text-muted hover:bg-background hover:text-foreground"}`}>
              <Icon className={`h-4 w-4 shrink-0 ${active ? "text-accent" : ""}`} aria-hidden />
              <span className="min-w-0"><span className={`block text-sm font-semibold ${active ? "text-foreground" : ""}`}>{item.label}</span><span className="hidden truncate text-xs text-muted sm:block">{item.detail}</span></span>
            </button>;
          })}
        </nav>

        <div id={`compare-panel-${view}`} role="tabpanel" className="p-4 sm:p-6">
          {view === "ask" && <div className="mx-auto max-w-4xl"><AskPanel sqlDatasetId={datasets[0]?.id} label="Ask across your data" placeholder="e.g. Which branch's orders were delivered late most often?" starters={STARTERS} onPinned={() => setPinVersion((v) => v + 1)} /></div>}
          {view === "links" && <div id="links"><div className="mb-5"><h2 className="text-lg font-semibold">Connections</h2><p className="mt-1 text-sm text-muted">Review shared values. Only confirmed links allow row joins.</p></div><LinksPanel links={links} onChange={loadLinks} /></div>}
          {view === "compare" && <div id="side-by-side"><div className="mb-5"><h2 className="text-lg font-semibold">Compare side by side</h2><p className="mt-1 text-sm text-muted">Each table is totalled on its own, so the result does not multiply rows.</p></div><CompareBuilder datasets={datasets} links={links ?? []} onPinned={() => setPinVersion((v) => v + 1)} /></div>}
          {view === "merge" && <div id="merge"><div className="mb-5"><h2 className="text-lg font-semibold">Merge tables</h2><p className="mt-1 text-sm text-muted">Append rows from compatible tables. Preview every mapping before saving.</p></div><MergeBuilder datasets={datasets} onPinned={() => setPinVersion((v) => v + 1)} /></div>}
        </div>
      </section>

      <details id="combined" className="group scroll-mt-5 rounded-2xl border border-line bg-surface">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-3 p-4 sm:p-5 [&::-webkit-details-marker]:hidden">
          <span><span className="block font-semibold">Combined dashboard</span><span className="text-sm text-muted">Your saved workspace-wide answers and comparisons</span></span>
          <ChevronDown className="h-4 w-4 shrink-0 text-muted transition group-open:rotate-180" aria-hidden />
        </summary>
        <div className="border-t border-line p-4 sm:p-5"><DashboardGrid endpoint="/across/dashboard" layoutEndpoint="/across/layout" version={pinVersion}
          empty={<p className="text-sm text-muted">Nothing pinned yet. Pin an answer or comparison to keep it here.</p>} /></div>
      </details>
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
  const [pickerView, setPickerView] = useState<"cards" | "table">("cards");
  const [previewView, setPreviewView] = useState<"table" | "cards">("table");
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
  const modeButton = (active: boolean) => `inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium ${active ? "bg-surface text-foreground shadow-sm" : "text-muted hover:text-foreground"}`;
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted"><span className="font-semibold text-foreground">{selected.length}</span> of 6 tables selected</p>
        <div role="tablist" aria-label="Table picker view" className="flex rounded-lg border border-line bg-background p-0.5">
          <button role="tab" aria-selected={pickerView === "cards"} onClick={() => setPickerView("cards")} className={modeButton(pickerView === "cards")}><Rows3 className="h-3.5 w-3.5" aria-hidden />Cards</button>
          <button role="tab" aria-selected={pickerView === "table"} onClick={() => setPickerView("table")} className={modeButton(pickerView === "table")}><List className="h-3.5 w-3.5" aria-hidden />Table</button>
        </div>
      </div>
      {pickerView === "cards" ? <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {datasets.map((d) => (
          <label key={d.id} className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition ${selected.includes(d.id) ? "border-accent bg-accent/5" : "border-line hover:border-accent/50"}`}>
            <input type="checkbox" checked={selected.includes(d.id)} onChange={() => choose(d.id)} disabled={(!selected.includes(d.id) && selected.length >= 6) || (!!selectedSource && sourceKey(d) !== selectedSource)} className="mt-1 accent-[var(--accent)]" />
            <span className="min-w-0"><span className="block text-sm font-medium">{d.name}</span><span className="mt-1 block text-xs text-muted">{d.columns.length} columns · {d.source === "live" ? "live" : "workspace"}</span></span>
          </label>
        ))}
      </div> : <div className="overflow-x-auto rounded-lg border border-line"><table className="min-w-full text-left text-sm">
        <thead className="bg-background text-xs text-muted"><tr><th className="w-10 px-3 py-2">Select</th><th className="px-3 py-2">Table</th><th className="px-3 py-2">Columns</th><th className="px-3 py-2">Source</th></tr></thead>
        <tbody>{datasets.map((d) => <tr key={d.id} className="border-t border-line/70"><td className="px-3 py-2"><input type="checkbox" aria-label={`Select ${d.name}`} checked={selected.includes(d.id)} onChange={() => choose(d.id)} disabled={(!selected.includes(d.id) && selected.length >= 6) || (!!selectedSource && sourceKey(d) !== selectedSource)} className="accent-[var(--accent)]" /></td><td className="px-3 py-2 font-medium">{d.name}</td><td className="px-3 py-2 text-muted">{d.columns.length}</td><td className="px-3 py-2 text-muted">{d.source === "live" ? "Live" : "Workspace"}</td></tr>)}</tbody>
      </table></div>}
      {selectedDatasets.length > 0 && <p className="text-xs text-muted">Select 2–6 tables from one source. Rows are read where they live; pamoq does not copy them.</p>}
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
          {fields.map((field, index) => <details key={`${field.name}-${index}`} open={index === 0} className="group rounded-xl border border-line bg-surface">
            <summary className="flex cursor-pointer list-none items-center justify-between gap-3 p-4 [&::-webkit-details-marker]:hidden"><span className="min-w-0"><span className="block font-medium">{field.label || field.name}</span><span className="block truncate text-xs text-muted">{Object.values(field.mappings).filter(Boolean).length} source columns aligned{field.reason ? ` · ${field.reason}` : ""}</span></span><span className="flex items-center gap-2">{field.confidence === "review" && <Badge tone="warn">Review</Badge>}<ChevronDown className="h-4 w-4 shrink-0 text-muted transition group-open:rotate-180" aria-hidden /></span></summary>
            <div className="flex flex-col gap-3 border-t border-line p-4">
            <div className="grid gap-3 sm:grid-cols-[1fr_1fr]">
              <label className="flex flex-col gap-1 text-xs text-muted">Output label<input className={select} value={field.label} onChange={(e) => updateField(index, { label: e.target.value })} /></label>
              <label className="flex flex-col gap-1 text-xs text-muted">Output column name<input className={select} value={field.name} onChange={(e) => updateField(index, { name: e.target.value })} /></label>
            </div>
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
            </div>
          </details>)}
          {fields.length === 0 && <p className="rounded-xl border border-dashed border-line p-5 text-sm text-muted">No shared fields found yet. Add output columns and select which source columns belong in each one.</p>}
          {plan.conflicts.length > 0 && <div className="rounded-xl border border-warn/30 bg-warn/5 p-4"><h3 className="flex items-center gap-2 text-sm font-semibold"><TriangleAlert className="h-4 w-4" aria-hidden />Review before merging</h3><ul className="mt-2 list-disc pl-5 text-sm text-muted">{plan.conflicts.map((c) => <li key={c}>{c}</li>)}</ul></div>}
          <div className="flex flex-wrap gap-2"><Button variant="secondary" onClick={previewMerge} disabled={busy !== null || fields.length === 0}><Eye className="h-4 w-4" aria-hidden />{busy === "preview" ? "Building preview…" : "Preview merged rows"}</Button>
            {preview && <Button onClick={saveMerge} disabled={busy !== null}>{busy === "save" ? "Adding…" : "Add merged table to dashboard"}</Button>}</div>
        </div>
      </>}
      {preview && <div className="overflow-hidden rounded-xl border border-line bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line p-4"><div><h3 className="font-semibold">Preview · {preview.row_count} sample rows</h3><p className="text-xs text-muted">The preview is limited to 50 rows. The dashboard card refreshes from the sources.</p></div><div role="tablist" aria-label="Preview layout" className="flex rounded-lg border border-line bg-background p-0.5"><button type="button" role="tab" aria-selected={previewView === "table"} onClick={() => setPreviewView("table")} className={modeButton(previewView === "table")}><List className="h-3.5 w-3.5" aria-hidden />Table</button><button type="button" role="tab" aria-selected={previewView === "cards"} onClick={() => setPreviewView("cards")} className={modeButton(previewView === "cards")}><Rows3 className="h-3.5 w-3.5" aria-hidden />Cards</button></div></div>
        {preview.warnings.length > 0 && <ul className="border-b border-line bg-warn/5 px-4 py-3 text-sm text-warn">{preview.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
        {previewView === "table" ? <div className="overflow-x-auto"><table className="min-w-full text-left text-xs"><thead className="bg-background"><tr>{preview.columns.map((c) => <th key={c.name} className="whitespace-nowrap px-3 py-2 font-semibold">{c.name}</th>)}</tr></thead><tbody>{preview.rows.slice(0, 12).map((row, i) => <tr key={i} className="border-t border-line/70">{row.map((value, j) => <td key={j} className="max-w-56 truncate px-3 py-2">{value == null ? <span className="text-muted">—</span> : String(value)}</td>)}</tr>)}</tbody></table></div> : <div className="grid gap-3 p-3 sm:grid-cols-2 lg:grid-cols-3">{preview.rows.slice(0, 12).map((row, i) => <article key={i} className="rounded-lg border border-line p-3"><h4 className="mb-2 text-xs font-semibold text-muted">Row {i + 1}</h4><dl className="flex flex-col gap-2">{preview.columns.map((column, j) => <div key={column.name} className="flex min-w-0 items-start justify-between gap-3 text-xs"><dt className="shrink-0 text-muted">{column.name}</dt><dd className="min-w-0 truncate text-right font-medium">{row[j] == null ? <span className="text-muted">—</span> : String(row[j])}</dd></div>)}</dl></article>)}</div>}
      </div>}
    </div>
  );
}

// --- Links -----------------------------------------------------------------------------------------

function LinksPanel({ links, onChange }: { links: DatasetLink[] | null; onChange: () => void }) {
  const [status, setStatus] = useState<DatasetLink["status"]>("suggested");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [search, setSearch] = useState("");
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

  async function decide(ids: string[], next: DatasetLink["status"]) {
    if (!ids.length) return;
    setBusy(true); setError(null);
    try {
      await Promise.all(ids.map((id) => api(`/links/${id}`, { method: "POST", body: JSON.stringify({ status: next }) })));
      setSelected(new Set());
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't update these links");
    } finally { setBusy(false); }
  }

  if (!links) return <LoadingCards count={2} label="Loading links" />;
  const suggested = links.filter((l) => l.status === "suggested");
  const confirmed = links.filter((l) => l.status === "confirmed");
  const rejected = links.filter((l) => l.status === "rejected");
  const counts = { suggested: suggested.length, confirmed: confirmed.length, rejected: rejected.length };
  const visible = links.filter((l) => l.status === status &&
    `${l.left.dataset} ${l.left.label} ${l.right.dataset} ${l.right.label} ${l.description}`.toLowerCase().includes(search.toLowerCase()));
  const tabClass = (active: boolean) => `rounded-md px-3 py-2 text-sm ${active ? "bg-surface font-semibold text-foreground shadow-sm" : "text-muted hover:text-foreground"}`;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-sm text-muted">{suggested.length} need review · {confirmed.length} confirmed</p>
        <Button variant="secondary" onClick={detect} disabled={busy}>{busy ? <><Spinner /> Scanning…</> : <><RefreshCw className="h-4 w-4" aria-hidden /> Scan for links</>}</Button></div>
      <p className="text-xs text-muted" aria-live="polite">{busy ? "Reading shared values from your available tables. This may take a little while." : found !== null ? `${found} possible links found in the last scan.` : "Live tables are scanned only when you ask, to avoid repeated reads from your database."}</p>
      {error && <Alert>{error}</Alert>}
      <div className="flex flex-col gap-3 rounded-xl border border-line bg-background p-3">
        <div role="tablist" aria-label="Link status" className="flex w-fit max-w-full flex-wrap rounded-lg border border-line bg-surface p-0.5">
          {(["suggested", "confirmed", "rejected"] as const).map((s) => <button key={s} type="button" role="tab" aria-selected={status === s} onClick={() => { setStatus(s); setSelected(new Set()); }} className={tabClass(status === s)}>{s === "suggested" ? "Needs review" : s[0].toUpperCase() + s.slice(1)} <span className="ml-1 tabular-nums text-muted">{counts[s]}</span></button>)}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Filter by table or column" aria-label="Filter links" className="min-w-48 flex-1 rounded-lg border border-line bg-surface px-3 py-2 text-sm" />
          <Button variant="ghost" className="px-2 py-1.5 text-xs" onClick={() => setSelected(new Set(visible.map((l) => l.id)))} disabled={!visible.length}>Select visible</Button>
          {selected.size > 0 && <><span className="text-xs text-muted">{selected.size} selected</span>
            {status === "suggested" && <><Button className="px-3 py-1.5 text-xs" onClick={() => decide([...selected], "confirmed")} disabled={busy}><Check className="h-3.5 w-3.5" aria-hidden />Confirm</Button><Button variant="secondary" className="px-3 py-1.5 text-xs" onClick={() => decide([...selected], "rejected")} disabled={busy}>Not related</Button></>}
            {status !== "suggested" && <Button variant="secondary" className="px-3 py-1.5 text-xs" onClick={() => decide([...selected], "suggested")} disabled={busy}>Undo decisions</Button>}
            <Button variant="ghost" className="px-2 py-1.5 text-xs" onClick={() => setSelected(new Set())}>Clear</Button></>}
        </div>
      </div>
      {links.length === 0 && <p className="rounded-lg border border-dashed border-line p-5 text-sm text-muted">No links found yet. Scan to find shared order numbers, branches, and other values.</p>}
      {visible.length === 0 && links.length > 0 && <p className="py-4 text-sm text-muted">No {status} links match this filter.</p>}
      <ul className="flex flex-col gap-2">{visible.map((l) => <LinkRow key={l.id} link={l} selected={selected.has(l.id)} onSelect={(checked) => setSelected((prev) => { const next = new Set(prev); checked ? next.add(l.id) : next.delete(l.id); return next; })} onDecide={(next) => decide([l.id], next)} />)}</ul>
    </div>
  );
}

function LinkRow({ link: l, selected, onSelect, onDecide }: { link: DatasetLink; selected: boolean; onSelect: (checked: boolean) => void; onDecide: (status: DatasetLink["status"]) => void }) {
  return (
    <li className={`flex gap-3 rounded-xl border p-3 ${selected ? "border-accent/50 bg-accent/5" : "border-line bg-surface"}`}>
      <input type="checkbox" checked={selected} onChange={(e) => onSelect(e.target.checked)} aria-label={`Select link between ${l.left.dataset} and ${l.right.dataset}`} className="mt-1 accent-[var(--accent)]" />
      <details className="group min-w-0 flex-1">
        <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-2 [&::-webkit-details-marker]:hidden"><span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-sm"><span className="truncate font-medium">{l.left.dataset}</span><span className="text-muted">{l.left.label}</span><ArrowLeftRight className="h-3.5 w-3.5 text-muted" aria-hidden /><span className="truncate font-medium">{l.right.dataset}</span><span className="text-muted">{l.right.label}</span></span><span className="flex items-center gap-2"><Badge tone={l.kind === "key" ? "accent" : "neutral"}>{l.kind === "key" ? "Records" : "Groups"}</Badge><ChevronDown className="h-4 w-4 text-muted transition group-open:rotate-180" aria-hidden /></span></summary>
        <div className="mt-3 flex flex-col gap-2 border-t border-line pt-3"><p className="text-sm text-muted">{l.description}</p><p className="text-xs text-muted tabular-nums">{l.matched.toLocaleString()} values match · {Math.round(l.match_pct * 100)}%{l.normalise === "digits" ? " · matched by digits" : ""}</p>
          {!l.plausible && <p className="flex items-center gap-1.5 text-xs text-warn"><TriangleAlert className="h-3.5 w-3.5" aria-hidden />Possible coincidence; review before confirming.</p>}
          <div className="flex flex-wrap gap-2"><Link href={`/app/datasets/${l.left.dataset_id}`} className="text-xs font-medium text-accent hover:underline">Open {l.left.dataset}</Link><Link href={`/app/datasets/${l.right.dataset_id}`} className="text-xs font-medium text-accent hover:underline">Open {l.right.dataset}</Link>
            {l.status === "suggested" && <><Button className="px-3 py-1.5 text-xs" onClick={() => onDecide("confirmed")}><Check className="h-3.5 w-3.5" aria-hidden />Confirm</Button><Button variant="secondary" className="px-3 py-1.5 text-xs" onClick={() => onDecide("rejected")}>Not related</Button></>}
            {l.status !== "suggested" && <Button variant="ghost" className="px-3 py-1.5 text-xs" onClick={() => onDecide("suggested")}>Undo decision</Button>}</div>
        </div>
      </details>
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

  function toggleDataset(id: string) {
    const current = items.some((it) => it.dataset_id === id);
    if (current) {
      if (items.length <= 2) return;
      setItems((list) => list.filter((it) => it.dataset_id !== id));
    } else if (items.length < 6) {
      const d = byId.get(id);
      if (d) setItems((list) => [...list, defaults(d, list[0])]);
    }
    setResult(null);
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
  return (
    <div className="flex flex-col gap-4">
      <details open className="rounded-xl border border-line bg-surface">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-3 p-4 [&::-webkit-details-marker]:hidden"><span><span className="block text-sm font-semibold">Datasets <span className="font-normal text-muted">· {items.length} selected</span></span><span className="text-xs text-muted">Choose two to six tables</span></span><ChevronDown className="h-4 w-4 text-muted" aria-hidden /></summary>
        <div className="grid gap-2 border-t border-line p-3 sm:grid-cols-2 lg:grid-cols-3">
          {datasets.map((d) => {
            const checked = items.some((it) => it.dataset_id === d.id);
            return <label key={d.id} className={`flex items-start gap-2 rounded-lg border px-3 py-2.5 text-sm ${checked ? "border-accent/50 bg-accent/5" : "border-line"}`}>
              <input type="checkbox" checked={checked} disabled={checked ? items.length <= 2 : items.length >= 6} onChange={() => toggleDataset(d.id)} className="mt-0.5 accent-[var(--accent)]" />
              <span className="min-w-0"><span className="block truncate font-medium">{d.name}</span><span className="text-xs text-muted">{numberCols(d).length} measures · {dateCols(d).length} dates</span></span>
            </label>;
          })}
        </div>
      </details>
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
            <li key={i} className="grid gap-3 rounded-xl border border-line bg-surface p-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="flex items-center justify-between gap-2 sm:col-span-2 lg:col-span-4"><h3 className="truncate text-sm font-semibold">{d?.name ?? "Dataset"}</h3><Button variant="ghost" className="px-2 py-1" disabled={items.length <= 2} onClick={() => toggleDataset(it.dataset_id)} aria-label={`Remove ${d?.name ?? "dataset"}`}><X className="h-4 w-4" aria-hidden /></Button></div>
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
            </li>
          );
        })}
      </ul>

      {by !== "total" && differentMeasures(items.map((it) => measureKind(it, byId.get(it.dataset_id)))) && (
        <p className="text-sm text-muted">These measure different things, so each dataset will be shown as its share of its own total.</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={run} disabled={busy}>{busy ? <><Spinner /> Comparing…</> : "Compare"}</Button>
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
