// Small typed client for the pamoq API (proxied at /api/v1).
import { activityArea, beginActivity, endActivity } from "@/lib/activity";

export type AgentCheck = { agent: string; status: "passed" | "revised" | "failed" | "skipped"; note: string };

export class ApiError extends Error {
  constructor(public status: number, message: string, public reference: string | null = null,
              public checks: AgentCheck[] = []) {
    super(reference ? `${message} Reference: ${reference}` : message);
  }
}

function messageFrom(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown })?.detail;
  if (typeof detail === "string") return detail;
  // Structured errors, e.g. a SQL run: { message, problems: [{ message, line, col }] }
  if (detail && typeof detail === "object" && "message" in detail) {
    const d = detail as { message: string; problems?: { message: string; line?: number | null }[] };
    const first = d.problems?.[0];
    return first ? `${d.message} ${first.line ? `Line ${first.line}: ` : ""}${first.message}` : d.message;
  }
  // FastAPI validation errors: [{ msg: "Value error, Enter a valid email address", ... }]
  if (Array.isArray(detail) && detail[0]?.msg) {
    return String(detail[0].msg).replace(/^Value error, /, "");
  }
  return status >= 500 ? "Something went wrong on our side. Please try again." : "Request failed";
}

let activeWorkspace: string | undefined;

export function setActiveWorkspace(id: string) {
  activeWorkspace = id;
}


function diagnosticArea(path: string) {
  if (path.startsWith("/app/datasets/")) return "build";
  if (path.startsWith("/app/connections") || path.startsWith("/app/new")) return "connection";
  if (path.startsWith("/app/team") || path.startsWith("/app/invitations")) return "team";
  if (path.startsWith("/app/compare")) return "analysis";
  if (path.startsWith("/app/settings")) return "settings";
  if (path === "/app") return "data";
  return "frontend";
}

export async function reportBrowserIssue(event: "browser_error" | "network_error"): Promise<string | null> {
  if (!window.location.pathname.startsWith("/app")) return null;
  const response = await fetch("/api/v1/diagnostics/browser", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(activeWorkspace ? { "X-Pamoq-Workspace": activeWorkspace } : {}) },
    body: JSON.stringify({ event, area: diagnosticArea(window.location.pathname) }),
    keepalive: true,
  }).catch(() => null);
  return response?.headers.get("X-Pamoq-Reference") ?? null;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const area = activityArea(path, init.method ?? "GET");
  if (area) beginActivity(area);
  try {
    const value = await request<T>(path, init);
    if (area) endActivity(area, true);
    return value;
  } catch (error) {
    if (area && !init.signal?.aborted) endActivity(area, false);
    else if (area) endActivity(area, true);
    throw error;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const isForm = init.body instanceof FormData;
  const headers = new Headers(init.headers);
  if (!isForm && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (activeWorkspace && !path.startsWith("/auth/")) headers.set("X-Pamoq-Workspace", activeWorkspace);
  let res: Response;
  try {
    res = await fetch(`/api/v1${path}`, {
      ...init,
      credentials: "same-origin",
      headers,
    });
  } catch {
    if (!init.signal?.aborted && navigator.onLine !== false && !path.startsWith("/diagnostics")) {
      reportBrowserIssue("network_error");
    }
    // The browser's own wording ("Failed to fetch", "Load failed") means nothing to people
    throw new ApiError(0, navigator.onLine === false
      ? "You're offline. Check your internet connection and try again."
      : "Couldn't reach pamoq just now. Please try again in a moment.");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if ([502, 503, 504].includes(res.status) && !(body && typeof body === "object" && "detail" in body)) {
    // A proxy's error page, not pamoq's own message: the api is restarting or overloaded
    throw new ApiError(res.status, "pamoq is restarting or busy. Please try again in a moment.");
  }
  if (res.status === 401 && !path.startsWith("/auth/") && window.location.pathname.startsWith("/app")) {
    // The session ran out while working: sign in again and come back to the same page
    window.location.assign(`/login?next=${encodeURIComponent(window.location.pathname + window.location.hash)}`);
  }
  if (!res.ok) {
    const detail = (body as { detail?: { checks?: unknown } } | null)?.detail;
    const checks = detail && Array.isArray(detail.checks) ? detail.checks as AgentCheck[] : [];
    throw new ApiError(res.status, messageFrom(body, res.status), res.headers.get("X-Pamoq-Reference"), checks);
  }
  return body as T;
}

export type WorkspaceChoice = { id: string; name: string; role: "owner" | "member" };
export type Me = {
  id: string;
  email: string;
  name: string;
  workspace: string;
  workspace_id: string;
  workspace_role: WorkspaceChoice["role"];
  workspaces: WorkspaceChoice[];
  pending_invitations: number;
};

export type ColumnType = "text" | "integer" | "decimal" | "boolean" | "date" | "timestamp";
export type Column = { name: string; label: string; type: ColumnType; nulls: number };

export type CleaningExample = { row: number; before: Cell; after: Cell; from?: string | null; to?: string | null; moved_to?: string | null };
export type CleaningStep = { kind: string; description: string; cells: number; examples?: CleaningExample[] };
export type PreviewColumn = {
  name: string;
  label: string;
  type: ColumnType;           // suggested type (after cleaning)
  original_type: ColumnType;  // type without cleaning
  nulls: number;
  cleaning: { steps: CleaningStep[]; changed_cells: number; suggested_type: ColumnType | null };
  role: ColumnRole;
  analyse: boolean;
};
export type PreviewRow = { index: number; values: (string | number | boolean | null)[]; originals: Record<string, string | number | boolean | null> };
export type Preview = {
  upload_id: string;
  filename: string;
  suggested_name: string;
  types: ColumnType[];
  row_count: number;
  columns: PreviewColumn[];
  rows: PreviewRow[];
  changed_rows: PreviewRow[];
  rows_with_changes: number;
  duplicate_rows: number;
};

export type DatasetStatus = "loading" | "analysing" | "building" | "ready" | "error";
export type Dataset = {
  id: string;
  name: string;
  table_name: string;
  source: "upload" | "connector" | "live";   // live: read from the person's database, never copied
  status: DatasetStatus;
  detail: string | null;
  row_count: number | null;
  columns: Column[];
  has_dashboard: boolean;
  improving: boolean;   // the AI is refining the dashboard shown
  connection_id: string | null;
  analysis: Analysis | null;
  cleaning: CleaningRecord | null;
  analysis_columns: string[] | null;
  created_at: string;
  updated_at: string;
};

export type Cell = string | number | boolean | null;
export type ChartKind = "number" | "bar" | "line" | "pie" | "table";
export type AnswerColumn = { name: string; kind: "number" | "date" | "text" };
export type ChartView = { chart?: ChartKind; x?: string | null; y?: string[] | null };
export type DashboardCard = {
  id: string; title: string; subtitle?: string | null; chart: ChartKind; width: "quarter" | "half" | "full"; pinned: boolean;
  hidden?: boolean; x?: string | null; y?: string[] | null; custom_title?: string | null;
  columns: AnswerColumn[]; rows: Cell[][]; error: string | null; reference?: string;
};
export type Answer = {
  id: string;
  question: string;
  title: string;
  subtitle?: string | null;
  view?: ChartView | null;
  summary: string;
  explanation: string;
  sql: string;
  chart: ChartKind;
  columns: AnswerColumn[];
  rows: Cell[][] | null; // null in history lists until re-run
  pinned: boolean;
  seconds: number;
  checks: AgentCheck[];
  rounds: number;
  warning: string | null;
  source_dataset_ids?: string[];
  used_tables?: string[];
  note?: string | null;          // e.g. "This data has no country column, so the answer uses “city” instead."
  created_at: string;
};
export type ColumnRole = "measure" | "category" | "date" | "identifier" | "contact" | "free_text" | "ignore";
export type AnalysedColumn = {
  name: string; header: string; type: ColumnType; filled_pct: number; distinct: number;
  display_name: string; role: ColumnRole | null; relevance: "core" | "supporting" | "ignore" | null; reason: string | null;
};
export type Analysis = { source: "ai" | "rules"; summary: string | null; columns: AnalysedColumn[]; error: string | null };
export type CleaningRecord = {
  source: "upload" | "sync"; row_count: number;
  columns: { label: string; steps: CleaningStep[]; changed_cells: number; applied: boolean }[];
  labels: string[]; changed_rows: PreviewRow[]; rows_with_changes: number;
  duplicate_rows: number; duplicates_removed: boolean;
  shifted_rows?: number; source_names?: string[];
};

export type ConnectorField = {
  name: string;
  label: string;
  kind: "text" | "url" | "secret" | "service_account" | "lines" | "request" | "sheet_tabs" | "database" | "incremental" | "choices";
  placeholder: string;
  help: string;
  required: boolean;
  options: [string, string, boolean][];   // choices: value, label, ticked by default
};
export type ConnectorInfo = { kind: string; title: string; description: string; fields: ConnectorField[] };
export type DashboardMode = "grouped" | "separate";
export type ConnectionDataset = Pick<Dataset, "id" | "name" | "status" | "table_name" | "row_count" | "detail" | "updated_at" | "improving">;
export type Connection = {
  id: string;
  kind: string;
  name: string;
  dashboard_mode: DashboardMode;
  config: Record<string, string>;
  secret_hint: string | null;
  request_text?: string | null;    // "GET · API key in the X-Key header · 2 headers" (never secrets)
  database_text?: string | null;   // "PostgreSQL · reader@db.example.com:5432/shop · TLS, verified · live (not copied)"
  status: "new" | "queued" | "syncing" | "ok" | "error";
  detail: string | null;
  schedule: Schedule;
  schedule_text: string;
  next_sync_at: string | null;
  queue_position: number | null;
  last_sync_at: string | null;
  created_at: string;
  datasets: ConnectionDataset[];
};

export type Schedule =
  | { type: "manual" }
  | { type: "interval"; hours: number; minutes?: number | null }
  | { type: "times"; times: string[]; days: number[] };
export type Workspace = { name: string; timezone: string };

export type ServiceAccount = {
  id: string;
  label: string;
  client_email: string;
  builtin: boolean;
  used_by: string[];
};

export type LinkSide = { dataset_id: string; dataset: string; column: string; label: string };
export type DatasetLink = {
  id: string; kind: "key" | "shared"; status: "suggested" | "confirmed" | "rejected"; plausible: boolean;
  description: string; match_pct: number; matched: number; normalise: "text" | "digits";
  left: LinkSide; right: LinkSide;
};
export type CompareItem = {
  dataset_id: string; measure: string | null; agg: "sum" | "avg" | "count";
  date_column?: string | null; category_column?: string | null;
};

export type SqlProblem = { message: string; line: number | null; col: number | null; start: number | null; end: number | null; kind: "error" | "safety" | "warning" };
export type SqlCheck = { ok: boolean; problems: SqlProblem[] };
export type SqlSuggestions = SqlCheck & { suggestions: { message: string; line: number | null }[]; improved_sql: string | null };
export type SchemaTable = {
  dataset_id: string; name: string; table: string; rows: number | null;
  columns: { name: string; label: string; type: ColumnType; role: ColumnRole | null; analysed: boolean }[];
  sample: { columns: string[]; rows: Cell[][] } | null;
};

// What a dashboard request ("remove the payment method chart") changed, and how to undo it
export type DashboardChange = {
  kind: "dashboard"; reply: string; done: string[]; added: Answer[];
  previous_layout: { order: string[]; cards: Record<string, unknown> };
};
