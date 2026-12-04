"use client";

import { Database, Lock, RefreshCw, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import { SecretInput, noAutofill } from "@/components/request-editor";
import { Alert, Badge, Button, Spinner } from "@/components/ui";

// A read-only connection to someone's own database. pamoq always encrypts the connection and checks
// the server's certificate, refuses accounts that can write, and (in live mode) never copies rows.

export type Engine = "postgres" | "mysql" | "mongodb";
export type DatabaseValue = {
  engine: Engine; host: string; port: string; database: string; schema: string; user: string; password: string;
  srv: boolean; auth_source: string; mode: "live" | "replica"; cache_minutes: number; tables: string[];
  change_log: boolean; publication: string; ca_cert: string; client_cert: string; client_key: string;
};
export const EMPTY_DATABASE: DatabaseValue = {
  engine: "postgres", host: "", port: "", database: "", schema: "", user: "", password: "", srv: false,
  auth_source: "", mode: "live", cache_minutes: 15, tables: [], change_log: false, publication: "pamoq",
  ca_cert: "", client_cert: "", client_key: "",
};

const ENGINES: { id: Engine; title: string; port: number }[] = [
  { id: "postgres", title: "PostgreSQL", port: 5432 },
  { id: "mysql", title: "MySQL / MariaDB", port: 3306 },
  { id: "mongodb", title: "MongoDB", port: 27017 },
];
const CACHE = [[0, "Don't keep results"], [5, "5 minutes"], [15, "15 minutes"], [60, "1 hour"], [360, "6 hours"]] as const;
type TableInfo = { name: string; rows: number; columns: number; fields: string[] };

const input = "w-full min-w-0 rounded-lg border border-line bg-background px-3 py-2 text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent/20";

// The submitted value: port as a number, empty optional fields left out
export function databasePayload(v: DatabaseValue) {
  return {
    engine: v.engine, host: v.host.trim(), port: v.port ? Number(v.port) : undefined, database: v.database.trim(),
    schema: v.engine === "postgres" && v.schema.trim() ? v.schema.trim() : undefined, user: v.user.trim(),
    password: v.password, srv: v.engine === "mongodb" ? v.srv : undefined,
    auth_source: v.engine === "mongodb" && v.auth_source.trim() ? v.auth_source.trim() : undefined,
    mode: v.mode, cache_minutes: v.cache_minutes, tables: v.tables,
    change_log: v.mode === "replica" && v.engine === "postgres" ? v.change_log : undefined,
    publication: v.mode === "replica" && v.engine === "postgres" && v.change_log ? v.publication.trim() || "pamoq" : undefined,
    ca_cert: v.ca_cert.trim() || undefined, client_cert: v.client_cert.trim() || undefined, client_key: v.client_key.trim() || undefined,
  };
}

// "postgres://reader:pw@db.example.com:5432/shop?sslmode=require" → the fields. Parsed in the browser only.
function parseUrl(text: string): Partial<DatabaseValue> | null {
  try {
    const u = new URL(text.trim());
    const scheme = u.protocol.replace(":", "");
    const engine: Engine | null = /^postgres(ql)?$/.test(scheme) ? "postgres" : /^(mysql|mariadb)$/.test(scheme) ? "mysql"
      : /^mongodb(\+srv)?$/.test(scheme) ? "mongodb" : null;
    if (!engine) return null;
    return {
      engine, host: u.hostname, port: u.port, database: decodeURIComponent(u.pathname.replace(/^\//, "")),
      user: decodeURIComponent(u.username), password: decodeURIComponent(u.password),
      srv: scheme === "mongodb+srv", auth_source: u.searchParams.get("authSource") ?? "",
      schema: u.searchParams.get("currentSchema") ?? u.searchParams.get("search_path") ?? "",
    };
  } catch { return null; }
}

export function DatabaseEditor({ value, onChange }: { value: DatabaseValue; onChange: (v: DatabaseValue) => void }) {
  const set = (patch: Partial<DatabaseValue>) => onChange({ ...value, ...patch });
  const [pasted, setPasted] = useState("");
  const [pasteNote, setPasteNote] = useState<string | null>(null);
  const [tables, setTables] = useState<TableInfo[] | null>(null);
  const [summary, setSummary] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showMtls, setShowMtls] = useState(!!value.client_cert);
  const engine = ENGINES.find((e) => e.id === value.engine)!;
  const mongo = value.engine === "mongodb";

  function applyPaste(text: string) {
    setPasted(text);
    if (!text.trim()) { setPasteNote(null); return; }
    const parsed = parseUrl(text);
    if (!parsed) { setPasteNote("That doesn't look like a postgres://, mysql:// or mongodb:// address."); return; }
    onChange({ ...value, ...parsed, tables: [] });
    setTables(null);
    setPasted("");                              // the password now sits in its masked field only
    setPasteNote("Filled in from the address. Check the fields below.");
  }

  async function listTables() {
    setLoading(true); setError(null);
    try {
      const r = await api<{ summary: string; tables: TableInfo[] }>("/connections/db-tables", {
        method: "POST", body: JSON.stringify({ kind: "database", values: { database: databasePayload({ ...value, tables: [] }) } }),
      });
      setTables(r.tables); setSummary(r.summary);
      // Start with every table ticked (up to 20); people untick what they don't want analysed
      if (!value.tables.length) set({ tables: r.tables.slice(0, 20).map((t) => t.name) });
    } catch (e) { setTables(null); setError(e instanceof Error ? e.message : "Couldn't reach the database"); }
    finally { setLoading(false); }
  }

  return (
    <div className="flex flex-col gap-5">
      <div role="radiogroup" aria-label="Database type" className="grid gap-2 sm:grid-cols-3">
        {ENGINES.map((e) => (
          <label key={e.id} className={`flex cursor-pointer items-center gap-2 rounded-lg border p-2.5 text-sm ${value.engine === e.id ? "border-accent bg-accent/5 font-medium" : "border-line"}`}>
            <input type="radio" name="db-engine" className="accent-[var(--accent)]" checked={value.engine === e.id}
              onChange={() => { set({ engine: e.id, tables: [] }); setTables(null); }} />
            <Database className="h-4 w-4 text-muted" aria-hidden /> {e.title}
          </label>
        ))}
      </div>

      <label className="flex flex-col gap-1.5 text-sm">
        <span className="font-medium">Paste a connection address (optional)</span>
        <input {...noAutofill} className={`${input} [-webkit-text-security:disc]`} value={pasted} onChange={(e) => applyPaste(e.target.value)}
          placeholder={mongo ? "mongodb+srv://reader:…@cluster0.abcde.mongodb.net/shop" : `${value.engine === "mysql" ? "mysql" : "postgres"}://reader:…@db.example.com:${engine.port}/shop`} />
        <span className="text-xs text-muted">{pasteNote ?? "It's split into the fields below in your browser; the address itself isn't sent or saved."}</span>
      </label>

      <div className="grid gap-3 sm:grid-cols-[1fr_7rem]">
        <TextInput label="Host" value={value.host} onChange={(v) => set({ host: v })} placeholder={mongo && value.srv ? "cluster0.abcde.mongodb.net" : "db.example.com"}
          hint="The server name only, without postgres:// or a port." />
        {!(mongo && value.srv) && <TextInput label="Port" value={value.port} onChange={(v) => set({ port: v.replace(/\D/g, "").slice(0, 5) })} placeholder={String(engine.port)} inputMode="numeric" />}
      </div>
      {mongo && (
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5 accent-[var(--accent)]" checked={value.srv} onChange={(e) => set({ srv: e.target.checked })} />
          <span>This is a <code>mongodb+srv://</code> address (MongoDB Atlas)<span className="block text-xs text-muted">pamoq looks up the servers itself and checks each address before connecting.</span></span>
        </label>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <TextInput label="Database" value={value.database} onChange={(v) => set({ database: v })} placeholder="shop" />
        {value.engine === "postgres" && <TextInput label="Schema (optional)" value={value.schema} onChange={(v) => set({ schema: v })} placeholder="public" />}
        {mongo && <TextInput label="Auth database (optional)" value={value.auth_source} onChange={(v) => set({ auth_source: v })} placeholder="admin" />}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <TextInput label="Read-only user" value={value.user} onChange={(v) => set({ user: v })} placeholder="pamoq_reader"
          hint="Create one just for pamoq. Accounts that can change data are refused." />
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="font-medium">Password</span>
          <SecretInput label="Password" value={value.password} onChange={(v) => set({ password: v })} />
        </label>
      </div>

      <fieldset className="flex flex-col gap-3 rounded-lg border border-line p-3">
        <legend className="flex items-center gap-1.5 px-1 text-sm font-medium"><Lock className="h-4 w-4 text-muted" aria-hidden /> Encryption</legend>
        <p className="flex items-start gap-2 text-sm"><ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-ok" aria-hidden />
          <span>Always on: the connection uses TLS and pamoq checks the server&apos;s certificate and name, so nothing is sent unencrypted or to the wrong server.</span></p>
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="font-medium">CA certificate (optional)</span>
          <textarea {...noAutofill} rows={3} className={`${input} font-mono text-xs`} value={value.ca_cert} onChange={(e) => set({ ca_cert: e.target.value })}
            placeholder={"-----BEGIN CERTIFICATE-----\n…"} />
          <span className="text-xs text-muted">Needed when the server&apos;s certificate isn&apos;t from a public authority: Amazon RDS, Supabase, Azure, or self-signed.</span>
        </label>
        {showMtls ? (
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="flex flex-col gap-1.5 text-sm"><span className="font-medium">Client certificate</span>
              <textarea {...noAutofill} rows={3} className={`${input} font-mono text-xs`} value={value.client_cert} onChange={(e) => set({ client_cert: e.target.value })} placeholder={"-----BEGIN CERTIFICATE-----\n…"} /></label>
            <label className="flex flex-col gap-1.5 text-sm"><span className="font-medium">Client key</span>
              <textarea {...noAutofill} rows={3} className={`${input} font-mono text-xs [-webkit-text-security:disc]`} value={value.client_key} onChange={(e) => set({ client_key: e.target.value })} placeholder={"-----BEGIN PRIVATE KEY-----\n…"} /></label>
          </div>
        ) : (
          <button type="button" onClick={() => setShowMtls(true)} className="self-start text-sm font-medium text-accent hover:underline">Add a client certificate (mutual TLS)</button>
        )}
      </fieldset>

      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">Where should the data stay?</legend>
        {([
          ["live", "In your database (recommended)", "pamoq reads it when a dashboard or question needs it. Rows aren't copied to pamoq; results are kept briefly, encrypted.", ShieldCheck],
          ["replica", "A replica in pamoq", "pamoq copies the tables once, then keeps the copy in sync by reading only what changed. Fast dashboards, and less load on your database.", RefreshCw],
        ] as const).map(([m, label, hint, Icon]) => (
          <label key={m} className={`flex cursor-pointer items-start gap-2 rounded-lg border p-2.5 text-sm ${value.mode === m ? "border-accent bg-accent/5" : "border-line"}`}>
            <input type="radio" name="db-mode" className="mt-0.5 accent-[var(--accent)]" checked={value.mode === m} onChange={() => set({ mode: m })} />
            <Icon className="mt-0.5 h-4 w-4 shrink-0 text-muted" aria-hidden />
            <span className="flex flex-col"><span className="font-medium">{label}</span><span className="text-xs text-muted">{hint}</span></span>
          </label>
        ))}
        {value.mode === "live" && (
          <label className="flex flex-wrap items-center gap-2 text-sm">
            <span>Keep results for</span>
            <select className="rounded-lg border border-line bg-background px-2 py-1.5 text-sm" value={value.cache_minutes}
              onChange={(e) => set({ cache_minutes: Number(e.target.value) })}>
              {CACHE.map(([n, l]) => <option key={n} value={n}>{l}</option>)}
            </select>
            <span className="text-xs text-muted">Shorter means fresher numbers and more queries on your database.</span>
          </label>
        )}
        {value.mode === "replica" && (
          <div className="flex flex-col gap-2 rounded-lg border border-line bg-background p-3 text-sm">
            <p className="text-xs text-muted">
              Each table is kept in sync the lightest way it allows: {mongo ? "change streams (on a replica set, like Atlas), " : value.engine === "postgres" ? "the change log if you set it up, " : ""}
              rows whose <code>updated_at</code> changed{value.engine === "postgres" ? " (or row versions)" : ""}, or a full re-read for tables without a primary key.
              Replicas count towards your workspace&apos;s storage limit. <a className="underline" href="/docs/databases#replica" target="_blank" rel="noopener noreferrer">How replicas work</a>
            </p>
            {value.engine === "postgres" && (
              <>
                <label className="flex items-start gap-2">
                  <input type="checkbox" className="mt-0.5 accent-[var(--accent)]" checked={value.change_log} onChange={(e) => set({ change_log: e.target.checked })} />
                  <span>Follow the change log (logical replication)
                    <span className="block text-xs text-muted">Only changes are read, deletes included. Needs a few settings on your server and an account with REPLICATION: <a className="underline" href="/docs/databases#change-log" target="_blank" rel="noopener noreferrer">set it up first</a>.</span>
                  </span>
                </label>
                {value.change_log && (
                  <label className="ml-6 flex flex-wrap items-center gap-2">
                    <span>Publication</span>
                    <input {...noAutofill} className={`${input} w-40`} value={value.publication} onChange={(e) => set({ publication: e.target.value })} placeholder="pamoq" />
                  </label>
                )}
              </>
            )}
          </div>
        )}
      </fieldset>

      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <Button type="button" variant="secondary" onClick={listTables} disabled={loading || !value.host || !value.database || !value.user || !value.password}>
            {loading && <Spinner />} Check access and choose tables
          </Button>
          {summary && !error && <span className="text-xs text-muted">{summary}</span>}
        </div>
        {error && <Alert>{error}</Alert>}
        {tables && (
          tables.length === 0 ? <Alert tone="warn">The account can&apos;t see any tables. Grant it SELECT on the tables pamoq should read.</Alert> : (
            <ul aria-label={mongo ? "Collections" : "Tables"} className="flex max-h-80 flex-col divide-y divide-line overflow-y-auto rounded-lg border border-line text-sm">
              {tables.map((t) => {
                const on = value.tables.includes(t.name);
                return (
                  <li key={t.name}>
                    <label className={`flex cursor-pointer items-start gap-3 px-3 py-2 ${on ? "" : "text-muted"}`}>
                      <input type="checkbox" className="mt-1 accent-[var(--accent)]" checked={on}
                        onChange={(e) => set({ tables: e.target.checked ? [...value.tables, t.name] : value.tables.filter((x) => x !== t.name) })} />
                      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                        <span className="flex items-center gap-2"><span className="font-medium text-foreground">{t.name}</span><Badge>{t.columns} {mongo ? "fields" : "columns"}</Badge></span>
                        <span className="text-xs tabular-nums">{t.rows < 0 ? "Size not counted yet" : `about ${t.rows.toLocaleString()} ${mongo ? "documents" : "rows"}`}</span>
                        <span className="truncate text-xs">{t.fields.join(", ")}{t.columns > t.fields.length ? "…" : ""}</span>
                      </span>
                    </label>
                  </li>
                );
              })}
            </ul>
          )
        )}
        {!tables && <p className="text-xs text-muted">pamoq connects, confirms the account can only read, and lists what it can see. Nothing is saved until you connect.</p>}
      </div>
    </div>
  );
}

function TextInput({ label, value, onChange, placeholder, hint, inputMode }: {
  label: string; value: string; onChange: (v: string) => void; placeholder?: string; hint?: string; inputMode?: "numeric";
}) {
  return (
    <label className="flex min-w-0 flex-col gap-1.5 text-sm">
      <span className="font-medium">{label}</span>
      <input {...noAutofill} className={input} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} inputMode={inputMode} />
      {hint && <span className="text-xs text-muted">{hint}</span>}
    </label>
  );
}
