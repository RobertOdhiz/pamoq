// Small typed client for the pamoq API (proxied at /api/v1).

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function messageFrom(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown })?.detail;
  if (typeof detail === "string") return detail;
  // FastAPI validation errors: [{ msg: "Value error, Enter a valid email address", ... }]
  if (Array.isArray(detail) && detail[0]?.msg) {
    return String(detail[0].msg).replace(/^Value error, /, "");
  }
  return status >= 500 ? "Something went wrong on our side. Please try again." : "Request failed";
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const isForm = init.body instanceof FormData;
  const res = await fetch(`/api/v1${path}`, {
    ...init,
    credentials: "same-origin",
    headers: isForm ? init.headers : { "Content-Type": "application/json", ...init.headers },
  });
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, messageFrom(body, res.status));
  return body as T;
}

export type Me = { id: string; email: string; name: string; workspace: string };

export type ColumnType = "text" | "integer" | "decimal" | "boolean" | "date" | "timestamp";
export type Column = { name: string; label: string; type: ColumnType; nulls: number };

export type Preview = {
  upload_id: string;
  filename: string;
  suggested_name: string;
  types: ColumnType[];
  row_count: number;
  columns: Column[];
  rows: (string | number | boolean | null)[][];
};

export type DatasetStatus = "loading" | "analysing" | "building" | "ready" | "error";
export type Dataset = {
  id: string;
  name: string;
  table_name: string;
  source: "upload" | "connector";
  status: DatasetStatus;
  detail: string | null;
  row_count: number | null;
  columns: Column[];
  has_dashboard: boolean;
  created_at: string;
  updated_at: string;
};

export type Cell = string | number | boolean | null;
export type ChartKind = "number" | "bar" | "line" | "pie" | "table";
export type AnswerColumn = { name: string; kind: "number" | "date" | "text" };
export type Answer = {
  id: string;
  question: string;
  title: string;
  summary: string;
  explanation: string;
  sql: string;
  chart: ChartKind;
  columns: AnswerColumn[];
  rows: Cell[][] | null; // null in history lists until re-run
  pinned: boolean;
  seconds: number;
  created_at: string;
};
