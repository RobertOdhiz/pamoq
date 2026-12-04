"use client";

import { Eye, EyeOff, Plus, Trash2 } from "lucide-react";
import { useId, useState } from "react";

// How pamoq calls an API, like Postman: authorization, headers and query parameters. Always GET:
// pamoq only fetches data, and refuses any other method. Secret values are masked here, sent
// encrypted, and never shown again after saving.

export type KV = { name: string; value: string; secret: boolean };
export type RequestValue = {
  auth: { type: "none" | "bearer" | "api_key" | "basic"; key_name: string; key_in: "header" | "query"; username: string; secret: string };
  headers: KV[];
  params: KV[];
};

export const EMPTY_REQUEST: RequestValue = {
  auth: { type: "none", key_name: "X-API-Key", key_in: "header", username: "", secret: "" },
  headers: [], params: [],
};

const SECRET_NAMES = /auth|cookie|key|token|secret|passw|signature|session/i;
const TABS = ["auth", "headers", "params"] as const;
type Tab = (typeof TABS)[number];
const input = "w-full min-w-0 rounded-lg border border-line bg-background px-3 py-2 text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent/20";
// Masked text, not type="password": browsers would autofill a saved login into a password field
export const noAutofill = { autoComplete: "off", spellCheck: false, "data-1p-ignore": true, "data-lpignore": "true", "data-bwignore": true, "data-form-type": "other" } as const;

export function SecretInput({ value, onChange, label, placeholder }: { value: string; onChange: (v: string) => void; label: string; placeholder?: string }) {
  const [show, setShow] = useState(false);
  return (
    <span className="flex min-w-0 items-center gap-1">
      <input {...noAutofill} aria-label={label} placeholder={placeholder} value={value} onChange={(e) => onChange(e.target.value)}
        className={`${input} ${show ? "" : "[-webkit-text-security:disc]"}`} />
      <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? `Hide ${label}` : `Show ${label}`}
        className="shrink-0 rounded-md p-2 text-muted hover:bg-background hover:text-foreground">
        {show ? <EyeOff className="h-4 w-4" aria-hidden /> : <Eye className="h-4 w-4" aria-hidden />}
      </button>
    </span>
  );
}

function Pairs({ items, onChange, noun }: { items: KV[]; onChange: (v: KV[]) => void; noun: "header" | "parameter" }) {
  const update = (i: number, patch: Partial<KV>) => onChange(items.map((kv, j) => {
    if (j !== i) return kv;
    const next = { ...kv, ...patch };
    if (patch.name !== undefined && SECRET_NAMES.test(patch.name)) next.secret = true;   // matches the server rule
    return next;
  }));
  return (
    <div className="flex flex-col gap-2">
      {items.length > 0 && (
        <div className="hidden grid-cols-[1fr_1.4fr_auto_auto] gap-2 px-1 text-xs text-muted sm:grid">
          <span>Name</span><span>Value</span><span>Secret</span><span className="w-8" />
        </div>
      )}
      {items.map((kv, i) => (
        <div key={i} className="grid grid-cols-[1fr_auto] gap-2 sm:grid-cols-[1fr_1.4fr_auto_auto] sm:items-center">
          <input {...noAutofill} aria-label={`${noun} ${i + 1} name`} placeholder={noun === "header" ? "e.g. Accept" : "e.g. status"}
            autoFocus={i === items.length - 1 && !kv.name && !kv.value}
            value={kv.name} onChange={(e) => update(i, { name: e.target.value })} className={`${input} font-mono`} />
          <span className="col-span-2 row-start-2 sm:col-span-1 sm:row-start-auto">
            {kv.secret
              ? <SecretInput label={`${noun} ${kv.name || i + 1} value`} value={kv.value} onChange={(v) => update(i, { value: v })} />
              : <input {...noAutofill} aria-label={`${noun} ${kv.name || i + 1} value`} placeholder={noun === "header" ? "e.g. application/json" : "e.g. paid"}
                  value={kv.value} onChange={(e) => update(i, { value: e.target.value })} className={`${input} font-mono`} />}
          </span>
          <label className="flex items-center gap-1.5 text-xs text-muted sm:justify-center" title="Stored encrypted and never shown again">
            <input type="checkbox" checked={kv.secret} disabled={SECRET_NAMES.test(kv.name)}
              onChange={(e) => update(i, { secret: e.target.checked })} className="accent-[var(--accent)]" />
            <span className="sm:sr-only">Secret</span>
          </label>
          <button type="button" onClick={() => onChange(items.filter((_, j) => j !== i))} aria-label={`Remove ${noun} ${kv.name || i + 1}`}
            className="row-start-1 col-start-2 justify-self-end rounded-md p-2 text-muted hover:bg-background hover:text-foreground sm:row-start-auto sm:col-start-auto">
            <Trash2 className="h-4 w-4" aria-hidden />
          </button>
        </div>
      ))}
      <button type="button" onClick={() => onChange([...items, { name: "", value: "", secret: false }])}
        className="flex items-center gap-1 self-start text-sm font-medium text-accent hover:underline">
        <Plus className="h-4 w-4" aria-hidden /> Add {noun}
      </button>
    </div>
  );
}

export function RequestEditor({ value, onChange, address }: { value: RequestValue; onChange: (v: RequestValue) => void; address: string }) {
  const [tab, setTab] = useState<Tab>("auth");
  const id = useId();
  const set = (patch: Partial<RequestValue>) => onChange({ ...value, ...patch });
  const setAuth = (patch: Partial<RequestValue["auth"]>) => set({ auth: { ...value.auth, ...patch } });
  const counts: Record<Tab, string> = {
    auth: value.auth.type === "none" ? "" : " ·",
    headers: value.headers.length ? ` (${value.headers.length})` : "",
    params: value.params.length ? ` (${value.params.length})` : "",
  };
  const label: Record<Tab, string> = { auth: "Authorization", headers: "Headers", params: "Query params" };

  // What will be sent, with secrets masked
  const mask = (kv: KV) => (kv.secret ? "••••" : kv.value);
  const params = [...value.params.filter((p) => p.name).map((p) => `${encodeURIComponent(p.name)}=${encodeURIComponent(mask(p))}`),
    ...(value.auth.type === "api_key" && value.auth.key_in === "query" ? [`${value.auth.key_name}=••••`] : [])];
  const headers = [
    ...(value.auth.type === "bearer" ? ["Authorization: Bearer ••••"] : []),
    ...(value.auth.type === "basic" ? [`Authorization: Basic (${value.auth.username || "username"} + password)`] : []),
    ...(value.auth.type === "api_key" && value.auth.key_in === "header" ? [`${value.auth.key_name}: ••••`] : []),
    ...value.headers.filter((h) => h.name).map((h) => `${h.name}: ${mask(h)}`),
  ];

  return (
    <fieldset className="flex flex-col gap-3 rounded-xl border border-line p-4">
      <legend className="px-1 text-sm font-medium">Request</legend>
      <p className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <span className="rounded-md bg-accent px-2 py-0.5 font-mono text-white">GET</span>
        pamoq only reads: every request is a GET, so it can never change anything in the other tool.
      </p>

      <div role="tablist" aria-label="Request settings" className="flex flex-wrap gap-1 border-b border-line"
        onKeyDown={(e) => {
          if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
          const shown = TABS;
          const i = shown.indexOf(tab);
          const next = shown[(i + (e.key === "ArrowRight" ? 1 : shown.length - 1)) % shown.length];
          setTab(next);
          document.getElementById(`${id}-${next}`)?.focus();
        }}>
        {TABS.map((t) => (
          <button key={t} id={`${id}-${t}`} type="button" role="tab" aria-selected={tab === t} tabIndex={tab === t ? 0 : -1}
            onClick={() => setTab(t)}
            className={`-mb-px border-b-2 px-3 py-1.5 text-sm ${tab === t ? "border-accent font-medium" : "border-transparent text-muted hover:text-foreground"}`}>
            {label[t]}<span className="text-accent">{counts[t]}</span>
          </button>
        ))}
      </div>

      <div role="tabpanel" aria-labelledby={`${id}-${tab}`} className="flex flex-col gap-3 text-sm">
        {tab === "auth" && (
          <>
            <label className="flex flex-col gap-1.5">
              <span className="text-muted">Type</span>
              <select value={value.auth.type} onChange={(e) => setAuth({ type: e.target.value as RequestValue["auth"]["type"] })} className={input}>
                <option value="none">No auth (public data)</option>
                <option value="bearer">Bearer token</option>
                <option value="api_key">API key</option>
                <option value="basic">Basic auth (username and password)</option>
              </select>
            </label>
            {value.auth.type === "bearer" && (
              <label className="flex flex-col gap-1.5"><span className="text-muted">Token</span>
                <SecretInput label="Token" placeholder="Paste the token" value={value.auth.secret} onChange={(v) => setAuth({ secret: v })} />
                <span className="text-xs text-muted">Sent as <code>Authorization: Bearer &lt;token&gt;</code>.</span>
              </label>
            )}
            {value.auth.type === "api_key" && (
              <>
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="flex flex-col gap-1.5"><span className="text-muted">Name</span>
                    <input {...noAutofill} value={value.auth.key_name} onChange={(e) => setAuth({ key_name: e.target.value })} className={`${input} font-mono`} />
                  </label>
                  <label className="flex flex-col gap-1.5"><span className="text-muted">Add to</span>
                    <select value={value.auth.key_in} onChange={(e) => setAuth({ key_in: e.target.value as "header" | "query" })} className={input}>
                      <option value="header">Header</option>
                      <option value="query">Query params</option>
                    </select>
                  </label>
                </div>
                <label className="flex flex-col gap-1.5"><span className="text-muted">Key</span>
                  <SecretInput label="API key" placeholder="Paste the key" value={value.auth.secret} onChange={(v) => setAuth({ secret: v })} />
                  <span className="text-xs text-muted">Use the exact name from the API&apos;s documentation, e.g. <code>X-API-Key</code> (header) or <code>api_key</code> (query).</span>
                </label>
              </>
            )}
            {value.auth.type === "basic" && (
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="flex flex-col gap-1.5"><span className="text-muted">Username</span>
                  <input {...noAutofill} value={value.auth.username} onChange={(e) => setAuth({ username: e.target.value })} className={input} />
                </label>
                <label className="flex flex-col gap-1.5"><span className="text-muted">Password</span>
                  <SecretInput label="Password" value={value.auth.secret} onChange={(v) => setAuth({ secret: v })} />
                </label>
              </div>
            )}
          </>
        )}
        {tab === "headers" && <Pairs noun="header" items={value.headers} onChange={(headers) => set({ headers })} />}
        {tab === "params" && <Pairs noun="parameter" items={value.params} onChange={(params) => set({ params })} />}
      </div>

      <details className="text-xs">
        <summary className="cursor-pointer text-muted hover:text-foreground">Preview the request</summary>
        <pre className="mt-2 overflow-x-auto rounded-lg bg-background p-3 font-mono leading-relaxed">
{`GET ${address || "https://…"}${params.length ? (address.includes("?") ? "&" : "?") + params.join("&") : ""}
${headers.join("\n")}`}
        </pre>
      </details>
    </fieldset>
  );
}
