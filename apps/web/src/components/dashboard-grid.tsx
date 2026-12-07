"use client";

import { IssueActions } from "@/components/issue-actions";

import { ArrowDown, ArrowUp, Eye, EyeOff, GripVertical, RefreshCw, RotateCcw, SlidersHorizontal, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, type ChartKind, type ChartView, type DashboardCard } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { AnswerChart } from "@/components/answer-chart";
import { ChartControls } from "@/components/chart-controls";
import { Alert, Button, Card, Skeleton, Spinner } from "@/components/ui";

const STAT_COLS: Record<number, string> = { 1: "sm:grid-cols-1", 2: "", 3: "lg:grid-cols-3", 4: "lg:grid-cols-4" };
const SPAN = { quarter: "sm:col-span-1", half: "sm:col-span-2", full: "sm:col-span-2 lg:col-span-4" };
const WIDTHS = [{ id: "quarter", label: "S" }, { id: "half", label: "M" }, { id: "full", label: "L" }] as const;

type Layout = { order: string[]; cards: Record<string, { title?: string; hidden?: boolean; width?: DashboardCard["width"]; chart?: ChartKind; x?: string | null; y?: string[] | null }> };

const layoutOf = (cards: DashboardCard[]): Layout => ({
  order: cards.map((c) => c.id),
  cards: Object.fromEntries(cards.map((c) => [c.id, { ...(c.custom_title ? { title: c.custom_title } : {}), hidden: !!c.hidden, width: c.width, chart: c.chart, x: c.x ?? null, y: c.y ?? null }])),
});

// The dashboard, drawn by pamoq from its own read-only queries. Customise: reorder, resize, change any
// chart, hide cards. Every change is saved for this dashboard.
export function DashboardGrid({ datasetId, version, onRebuild, endpoint, layoutEndpoint, empty }: {
  datasetId?: string; version: string | number; onRebuild?: () => void;
  endpoint?: string;            // defaults to the dataset's dashboard
  layoutEndpoint?: string;      // where the person's layout is saved
  empty?: ReactNode;            // shown when there are no cards
}) {
  const url = endpoint ?? `/datasets/${datasetId}/dashboard`;
  const saveUrl = layoutEndpoint ?? `/datasets/${datasetId}/layout`;
  const [cards, setCards] = useState<DashboardCard[] | null>(null);
  const [needsRebuild, setNeedsRebuild] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [loaded, setLoaded] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [dragId, setDragId] = useState<string | null>(null);
  const [saved, setSaved] = useState<"idle" | "saving" | "saved">("idle");
  const key = `${url}-${version}-${refresh}`;
  const refreshing = loaded !== key;
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    let stop = false;
    api<{ cards: DashboardCard[]; needs_rebuild: boolean }>(url)
      .then((d) => { if (!stop) { setCards(d.cards); setNeedsRebuild(d.needs_rebuild); setError(null); } })
      .catch((e) => { if (!stop) setError(e instanceof Error ? e.message : "Couldn't load the dashboard"); })
      .finally(() => { if (!stop) setLoaded(key); });
    return () => { stop = true; };
  }, [url, version, refresh, key]);

  function update(next: DashboardCard[]) {
    setCards(next);
    setSaved("saving");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      api(saveUrl, { method: "PUT", body: JSON.stringify(layoutOf(next)) })
        .then(() => setSaved("saved")).catch(() => setSaved("idle"));
    }, 400);
  }
  const patch = (id: string, p: Partial<DashboardCard>) => cards && update(cards.map((c) => (c.id === id ? { ...c, ...p } : c)));
  function move(id: string, by: number) {
    if (!cards) return;
    const visible = cards.filter((c) => !c.hidden);
    const i = visible.findIndex((c) => c.id === id);
    const other = visible[i + by];
    if (!other) return;
    const a = cards.findIndex((c) => c.id === id), b = cards.findIndex((c) => c.id === other.id);
    const next = [...cards];
    [next[a], next[b]] = [next[b], next[a]];
    update(next);
  }
  function dropOn(target: string) {
    if (!cards || !dragId || dragId === target) return;
    const next = cards.filter((c) => c.id !== dragId);
    next.splice(next.findIndex((c) => c.id === target), 0, cards.find((c) => c.id === dragId)!);
    update(next);
    setDragId(null);
  }
  async function reset() {
    await api(saveUrl, { method: "PUT", body: JSON.stringify({ order: [], cards: {} }) }).catch(() => {});
    setRefresh((r) => r + 1);
  }
  async function unpin(id: string) {
    setCards((cs) => cs?.filter((c) => c.id !== id) ?? null);
    await api(`/questions/${id}/pin`, { method: "DELETE" }).catch(() => setRefresh((r) => r + 1));
  }

  if (error) return <Alert>{error}</Alert>;
  if (!cards) return (
    <div role="status" aria-label="Loading dashboard" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-24 w-full rounded-2xl" />)}
      <Skeleton className="h-72 w-full rounded-2xl sm:col-span-2 lg:col-span-4" />
    </div>
  );
  if (!cards.length && empty && !needsRebuild) return <>{empty}</>;
  if (needsRebuild && !cards.length && onRebuild) return (
    <Card className="flex flex-col items-start gap-3">
      <p>This dashboard was made with an older version of pamoq. Rebuild it to see your charts.</p>
      <Button onClick={onRebuild}><RefreshCw className="h-4 w-4" aria-hidden /> Rebuild dashboard</Button>
    </Card>
  );

  const visible = cards.filter((c) => !c.hidden);
  const hidden = cards.filter((c) => c.hidden);
  const stats = visible.filter((c) => c.chart === "number");
  const charts = visible.filter((c) => c.chart !== "number");

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-end gap-2 text-sm">
        {editing && <span className="mr-auto text-muted" aria-live="polite">{saved === "saving" ? "Saving…" : saved === "saved" ? "Saved" : "Drag cards, or use the arrows, to reorder"}</span>}
        {editing && <Button variant="ghost" className="px-3 py-1.5" onClick={reset}><RotateCcw className="h-4 w-4" aria-hidden /> Reset layout</Button>}
        <Button variant={editing ? "primary" : "ghost"} className="px-3 py-1.5" onClick={() => setEditing((e) => !e)} aria-pressed={editing}>
          <SlidersHorizontal className="h-4 w-4" aria-hidden /> {editing ? "Done" : "Customise"}
        </Button>
      </div>
      {editing ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {visible.map((c, i) => (
            <EditableCard key={c.id} c={c} first={i === 0} last={i === visible.length - 1} dragging={dragId === c.id}
              onMove={(by) => move(c.id, by)} onPatch={(p) => patch(c.id, p)} onUnpin={() => unpin(c.id)}
              onDragStart={() => setDragId(c.id)} onDrop={() => dropOn(c.id)} />
          ))}
        </div>
      ) : (
        <>
          {/* Headline numbers share their row evenly (3 tiles → thirds), charts follow on a 4-column grid */}
          {stats.length > 0 && (
            <div className={`grid gap-3 sm:grid-cols-2 ${STAT_COLS[Math.min(stats.length, 4)]}`}>
              {stats.map((c) => <CardView key={c.id} c={c} onUnpin={unpin} />)}
            </div>
          )}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {charts.map((c) => <CardView key={c.id} c={c} onUnpin={unpin} />)}
          </div>
        </>
      )}
      {hidden.length > 0 && (
        <details className="text-sm" open={editing}>
          <summary className="cursor-pointer text-muted hover:text-foreground">{hidden.length} hidden chart{hidden.length === 1 ? "" : "s"}</summary>
          <ul className="mt-2 flex flex-wrap gap-2">
            {hidden.map((c) => (
              <li key={c.id}>
                <button type="button" onClick={() => patch(c.id, { hidden: false })}
                  className="flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 hover:border-accent/60">
                  <Eye className="h-3.5 w-3.5" aria-hidden /> Show “{c.title}”
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
      {!editing && (
        <div className="flex items-center justify-end gap-2 text-sm text-muted">
          <Button variant="ghost" className="px-3 py-1.5" onClick={() => setRefresh((r) => r + 1)} disabled={refreshing}>
            {refreshing ? <Spinner /> : <RefreshCw className="h-4 w-4" aria-hidden />} Refresh numbers
          </Button>
        </div>
      )}
    </div>
  );
}

function Body({ c }: { c: DashboardCard }) {
  if (c.error) return (
    <div className="space-y-1 text-sm text-muted">
      <p>Couldn&apos;t load this chart: {c.error}</p>
      {c.reference && <><p className="break-all text-xs">Reference <code>{c.reference}</code></p><IssueActions reference={c.reference} /></>}
    </div>
  );
  if (c.chart === "number") return <Stat card={c} />;
  return <AnswerChart chart={c.chart} columns={c.columns} rows={c.rows} x={c.x} y={c.y} />;
}

function Heading({ c, children }: { c: DashboardCard; children?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-2">
      <div className="flex min-w-0 flex-col gap-0.5">
        <h3 className="text-sm font-medium text-pretty">{c.title}</h3>
        {c.subtitle && <p className="text-xs text-muted text-pretty">{c.subtitle}</p>}
      </div>
      {children}
    </div>
  );
}

function CardView({ c, onUnpin }: { c: DashboardCard; onUnpin: (id: string) => void }) {
  return (
    <Card className={`flex min-w-0 flex-col gap-3 ${c.chart === "number" ? "" : SPAN[c.width]}`}>
      <Heading c={c}>
        {c.pinned && (
          <button type="button" onClick={() => onUnpin(c.id)} aria-label={`Remove “${c.title}” from the dashboard`}
            className="-m-1 rounded-md p-1 text-muted hover:bg-background hover:text-foreground">
            <X className="h-4 w-4" aria-hidden />
          </button>
        )}
      </Heading>
      <Body c={c} />
    </Card>
  );
}

function EditableCard({ c, first, last, dragging, onMove, onPatch, onUnpin, onDragStart, onDrop }: {
  c: DashboardCard; first: boolean; last: boolean; dragging: boolean;
  onMove: (by: number) => void; onPatch: (p: Partial<DashboardCard>) => void; onUnpin: () => void;
  onDragStart: () => void; onDrop: () => void;
}) {
  const [over, setOver] = useState(false);
  const [controls, setControls] = useState(false);
  const icon = "rounded-md p-1.5 text-muted hover:bg-background hover:text-foreground disabled:opacity-30";
  return (
    <Card draggable onDragStart={(e) => { e.dataTransfer.effectAllowed = "move"; onDragStart(); }}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); onDrop(); }}
      className={`flex min-w-0 flex-col gap-3 ${SPAN[c.width]} ${dragging ? "opacity-50" : ""} ${over ? "ring-2 ring-accent" : ""}`}>
      <div className="flex flex-wrap items-center gap-1 border-b border-line pb-2">
        <GripVertical className="h-4 w-4 cursor-grab text-muted" aria-hidden />
        <button type="button" className={icon} disabled={first} onClick={() => onMove(-1)} aria-label={`Move “${c.title}” earlier`}><ArrowUp className="h-4 w-4" aria-hidden /></button>
        <button type="button" className={icon} disabled={last} onClick={() => onMove(1)} aria-label={`Move “${c.title}” later`}><ArrowDown className="h-4 w-4" aria-hidden /></button>
        <div role="radiogroup" aria-label={`Size of “${c.title}”`} className="ml-1 flex rounded-md border border-line p-0.5 text-xs">
          {WIDTHS.map((w) => (
            <button key={w.id} type="button" role="radio" aria-checked={c.width === w.id} onClick={() => onPatch({ width: w.id })}
              className={`rounded px-2 py-0.5 ${c.width === w.id ? "bg-accent text-white" : "text-muted hover:text-foreground"}`}>{w.label}</button>
          ))}
        </div>
        <button type="button" onClick={() => setControls((v) => !v)} aria-expanded={controls}
          className={`${icon} ml-auto flex items-center gap-1 text-xs`}><SlidersHorizontal className="h-4 w-4" aria-hidden /> Chart</button>
        <button type="button" className={icon} onClick={() => onPatch({ hidden: true })} aria-label={`Hide “${c.title}”`} title="Hide"><EyeOff className="h-4 w-4" aria-hidden /></button>
        {c.pinned && <button type="button" className={icon} onClick={onUnpin} aria-label={`Remove “${c.title}” from the dashboard`} title="Remove"><X className="h-4 w-4" aria-hidden /></button>}
      </div>
      <Heading c={c} />
      {controls && !c.error && (
        <ChartControls columns={c.columns} value={{ chart: c.chart, x: c.x, y: c.y }}
          onChange={(v: ChartView & { chart: ChartKind }) => onPatch({ chart: v.chart, x: v.x ?? null, y: v.y ?? null })} />
      )}
      <Body c={c} />
    </Card>
  );
}

function Stat({ card }: { card: DashboardCard }) {
  const i = card.columns.findIndex((c) => c.kind === "number");
  const v = card.rows[0]?.[i >= 0 ? i : 0];
  return <span className="text-3xl font-semibold tracking-tight tabular-nums">{v == null ? "–" : formatNumber(v)}</span>;
}
