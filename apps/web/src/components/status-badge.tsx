import type { DatasetStatus } from "@/lib/api";

const STYLES: Record<DatasetStatus, [string, string]> = {
  loading: ["Preparing", "bg-warn/10 text-warn"],
  analysing: ["Preparing", "bg-warn/10 text-warn"],
  building: ["Preparing", "bg-warn/10 text-warn"],
  ready: ["Ready", "bg-ok/10 text-ok"],
  error: ["Needs attention", "bg-bad/10 text-bad"],
};

export function StatusBadge({ status }: { status: DatasetStatus }) {
  if (status === "ready") return null;  // normal state needs no badge
  const [label, cls] = STYLES[status];
  return <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs font-medium ${cls}`}>{label}</span>;
}
