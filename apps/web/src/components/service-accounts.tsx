"use client";

import { Check, Plus } from "lucide-react";
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { api, type ServiceAccount } from "@/lib/api";
import { Alert, Button, Spinner } from "@/components/ui";

export function CopyEmail({ email }: { email: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <span className="inline-flex max-w-full items-center gap-2 rounded-lg border border-line bg-background py-1 pl-3 pr-1">
      <span className="truncate text-sm">{email}</span>
      <button type="button" onClick={async () => {
        try { await navigator.clipboard.writeText(email); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* clipboard blocked */ }
      }} className="shrink-0 rounded-md px-2 py-1 text-xs font-medium text-accent hover:bg-accent/10">
        {copied ? <span className="inline-flex items-center gap-1 text-ok"><Check className="h-3.5 w-3.5" aria-hidden />Copied</span> : "Copy"}
      </button>
    </span>
  );
}

// Paste or upload a service-account JSON key. pamoq checks it with Google before saving.
export function AddServiceAccount({ onAdded, onCancel }: { onAdded: (a: ServiceAccount) => void; onCancel?: () => void }) {
  const [keyJson, setKeyJson] = useState("");
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (file) setKeyJson(await file.text());
  }

  async function save() {
    setBusy(true); setError(null);
    try {
      const a = await api<ServiceAccount>("/google/service-accounts", { method: "POST", body: JSON.stringify({ key_json: keyJson, label: label || undefined }) });
      setKeyJson(""); setLabel("");
      onAdded(a);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not add the account");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line bg-background p-4">
      <div className="flex flex-col gap-1 text-sm">
        <p className="font-medium">Add a Google service account</p>
        <ol className="list-decimal pl-5 text-muted">
          <li>In Google Cloud, open IAM &amp; Admin → Service accounts and create an account (no roles needed).</li>
          <li>Open it → Keys → Add key → JSON. A key file downloads.</li>
          <li>Turn on the Google Sheets API for that project (APIs &amp; Services → Library).</li>
        </ol>
      </div>
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="font-medium">Key file</span>
        <input type="file" accept="application/json,.json" onChange={onFile}
          className="text-sm file:mr-3 file:rounded-lg file:border file:border-line file:bg-surface file:px-3 file:py-1.5 file:text-sm" />
        <textarea value={keyJson} onChange={(e) => setKeyJson(e.target.value)} rows={4} spellCheck={false}
          placeholder='…or paste its contents: { "type": "service_account", … }'
          className="rounded-lg border border-line bg-surface px-3 py-2 font-mono text-xs outline-none focus:border-accent" />
      </label>
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="font-medium">Name (optional)</span>
        <input value={label} onChange={(e) => setLabel(e.target.value)} maxLength={80} placeholder="e.g. Finance team"
          className="rounded-lg border border-line bg-surface px-3 py-2 outline-none focus:border-accent" />
      </label>
      <p className="text-xs text-muted">The key is checked with Google, then stored encrypted. It&apos;s never shown again.</p>
      {error && <Alert>{error}</Alert>}
      <div className="flex gap-2">
        <Button type="button" onClick={save} disabled={busy || keyJson.trim().length < 20}>{busy && <Spinner />} Add account</Button>
        {onCancel && <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>}
      </div>
    </div>
  );
}

// Settings: every service account the workspace can use, with who uses it
export function ServiceAccountList({ accounts, onChange }: { accounts: ServiceAccount[]; onChange: () => void }) {
  const [adding, setAdding] = useState(false);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function remove(id: string) {
    setError(null);
    try { await api(`/google/service-accounts/${id}`, { method: "DELETE" }); onChange(); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not remove"); }
    setConfirm(null);
  }

  return (
    <div className="flex flex-col gap-3">
      {accounts.length === 0 && !adding && (
        <p className="text-sm text-muted">No service accounts yet. Add one to connect private sheets without making them public.</p>
      )}
      <ul className="flex flex-col gap-2">
        {accounts.map((a) => (
          <li key={a.id} className="flex flex-col gap-2 rounded-xl border border-line bg-surface p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex min-w-0 flex-col gap-1.5">
              <span className="font-medium">{a.label}{a.builtin && <span className="ml-2 rounded-full bg-accent/10 px-2 py-0.5 text-xs font-medium text-accent">Provided by pamoq</span>}</span>
              <CopyEmail email={a.client_email} />
              <span className="text-xs text-muted">{a.used_by.length ? `Used by ${a.used_by.join(", ")}` : "Not used by any connection yet"}</span>
            </div>
            {!a.builtin && (confirm === a.id ? (
              <span className="flex items-center gap-2">
                <span className="text-sm text-muted">Remove this account?</span>
                <Button variant="secondary" className="text-bad" onClick={() => remove(a.id)}>Remove</Button>
                <Button variant="ghost" onClick={() => setConfirm(null)}>Keep</Button>
              </span>
            ) : (
              <Button variant="ghost" onClick={() => setConfirm(a.id)}>Remove</Button>
            ))}
          </li>
        ))}
      </ul>
      {error && <Alert>{error}</Alert>}
      {adding
        ? <AddServiceAccount onAdded={() => { setAdding(false); onChange(); }} onCancel={() => setAdding(false)} />
        : <div><Button variant="secondary" onClick={() => setAdding(true)}>Add service account</Button></div>}
    </div>
  );
}

// Connection form: choose how pamoq may open the sheet.
// value: "" = public link, "pending" = private but no account chosen yet, otherwise an account id.
export function SheetAccessPicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [accounts, setAccounts] = useState<ServiceAccount[] | null>(null);
  const [addingAnother, setAddingAnother] = useState(false);
  const initial = useRef({ value, onChange });
  const isPrivate = value !== "";

  // Default to private when the workspace already has an account (decided once, on load)
  useEffect(() => {
    api<ServiceAccount[]>("/google/service-accounts").then((list) => {
      setAccounts(list);
      if (initial.current.value === "" && list.length) initial.current.onChange(list[0].id);
    }).catch(() => setAccounts([]));
  }, []);

  const chosen = accounts?.find((a) => a.id === value);
  const option = (checked: boolean, onSelect: () => void, title: string, hint: string) => (
    <label className={`flex cursor-pointer gap-3 rounded-lg border p-3 ${checked ? "border-accent bg-accent/5" : "border-line hover:border-accent/40"}`}>
      <input type="radio" name="sheet-access" className="mt-1 accent-[var(--accent)]" checked={checked} onChange={onSelect} />
      <span className="flex flex-col"><span className="text-sm font-medium">{title}</span><span className="text-xs text-muted">{hint}</span></span>
    </label>
  );
  const added = (a: ServiceAccount) => { setAccounts([...(accounts ?? []), a]); onChange(a.id); setAddingAnother(false); };

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-2 text-sm font-medium">How can pamoq open this sheet?</legend>
      {option(isPrivate, () => onChange(accounts?.[0]?.id ?? "pending"),
        "Share it with a service account (private)", "Only that account can read it. Nobody else gets access.")}
      {isPrivate && (
        <div className="ml-9 flex flex-col gap-3 text-sm">
          {accounts === null ? <Spinner className="text-muted" /> : accounts.length === 0 ? (
            <AddServiceAccount onAdded={added} />
          ) : (
            <>
              {accounts.length > 1 && (
                <select aria-label="Service account" value={value} onChange={(e) => onChange(e.target.value)}
                  className="rounded-lg border border-line bg-surface px-3 py-2">
                  {accounts.map((a) => <option key={a.id} value={a.id}>{a.label} ({a.client_email})</option>)}
                </select>
              )}
              {chosen && (
                <div className="flex flex-col gap-2">
                  <span>In Google Sheets, click <strong>Share</strong>, add this email as a <strong>Viewer</strong>, then paste the sheet link above:</span>
                  <CopyEmail email={chosen.client_email} />
                </div>
              )}
              {addingAnother
                ? <AddServiceAccount onAdded={added} onCancel={() => setAddingAnother(false)} />
                : <button type="button" onClick={() => setAddingAnother(true)} className="inline-flex items-center gap-1 self-start text-sm font-medium text-accent hover:underline"><Plus className="h-4 w-4" aria-hidden />Add another service account</button>}
            </>
          )}
        </div>
      )}
      {option(!isPrivate, () => { onChange(""); setAddingAnother(false); }, "Anyone with the link can view",
        "Quickest, but anyone who gets the link can open the sheet.")}
    </fieldset>
  );
}
