"use client";

import { useState, type FormEvent } from "react";
import { api, type Connection, type ConnectorInfo, type Schedule } from "@/lib/api";
import { ScheduleEditor, describeSchedule } from "@/components/schedule-editor";
import { SheetAccessPicker } from "@/components/service-accounts";
import { Feedback } from "@/components/feedback";
import { EMPTY_REQUEST, RequestEditor, type RequestValue } from "@/components/request-editor";
import { DEFAULT_TABS, SheetTabsPicker, type TabsSetting } from "@/components/sheet-tabs-picker";
import { DatabaseEditor, EMPTY_DATABASE, databasePayload, type DatabaseValue } from "@/components/database-editor";
import { EMPTY_INCREMENTAL, IncrementalEditor, type IncrementalValue } from "@/components/incremental-editor";
import { Alert, Button, Field, Spinner, TextArea } from "@/components/ui";

// One form for every connector. The schedule starts collapsed: the default suits most people.
export function ConnectForm({ connector, tz, onCreated }:
  { connector: ConnectorInfo; tz: string; onCreated: (c: Connection) => void }) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [req, setReq] = useState<RequestValue>(EMPTY_REQUEST);
  const [tabs, setTabs] = useState<TabsSetting>(DEFAULT_TABS);
  const [db, setDb] = useState<DatabaseValue>(EMPTY_DATABASE);
  const [inc, setInc] = useState<IncrementalValue>(EMPTY_INCREMENTAL);
  const hasIncremental = connector.fields.some((f) => f.kind === "incremental");
  const [choices, setChoices] = useState<Record<string, string[]>>(() => Object.fromEntries(
    connector.fields.filter((f) => f.kind === "choices").map((f) => [f.name, f.options.filter((o) => o[2]).map((o) => o[0])])));
  const isPayments = connector.kind === "paystack" || connector.kind === "flutterwave";
  const isDatabase = connector.fields.some((f) => f.kind === "database");
  const hasTabs = connector.fields.some((f) => f.kind === "sheet_tabs");
  // Several tabs need private access; with a public link pamoq reads the tab in the link
  const privateAccess = !!values.service_account && values.service_account !== "pending";
  const [name, setName] = useState("");
  const [schedule, setSchedule] = useState<Schedule>({ type: "interval", hours: 6 });
  const [editSchedule, setEditSchedule] = useState(false);
  const [busy, setBusy] = useState<null | "test" | "save">(null);
  const [error, setError] = useState<string | null>(null);
  const [tested, setTested] = useState<string | null>(null);

  const set = (k: string, v: string) => { setValues((p) => ({ ...p, [k]: v })); setTested(null); };
  const hasRequest = connector.fields.some((f) => f.kind === "request");
  const body = () => JSON.stringify({ kind: connector.kind, name: name || undefined,
    values: { ...values, ...(hasRequest ? { request: req } : {}), ...(isDatabase ? { database: databasePayload(db) } : {}),
      ...(hasIncremental ? { incremental: inc } : {}), ...choices,
      ...(hasTabs ? { tabs: privateAccess ? tabs : { mode: "link", gids: [], combine: false } } : {}) }, schedule });

  async function test() {
    setBusy("test"); setError(null); setTested(null);
    try { setTested((await api<{ message: string }>("/connections/test", { method: "POST", body: body() })).message); }
    catch (e) { setError(e instanceof Error ? e.message : "Test failed"); }
    finally { setBusy(null); }
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy("save"); setError(null);
    try { onCreated(await api<Connection>("/connections", { method: "POST", body: body() })); }
    catch (err) { setError(err instanceof Error ? err.message : "Could not connect"); setBusy(null); }
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-5">
      {connector.fields.map((f) => f.kind === "choices" ? (
        <fieldset key={f.name} className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium">{f.label}</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {f.options.map(([value, label]) => {
              const on = (choices[f.name] ?? []).includes(value);
              return (
                <label key={value} className={`flex cursor-pointer items-center gap-2 rounded-lg border p-2.5 text-sm ${on ? "border-accent bg-accent/5" : "border-line"}`}>
                  <input type="checkbox" className="accent-[var(--accent)]" checked={on} onChange={(e) => {
                    setChoices((c) => ({ ...c, [f.name]: e.target.checked ? [...(c[f.name] ?? []), value] : (c[f.name] ?? []).filter((x) => x !== value) }));
                    setTested(null);
                  }} />
                  {label}
                </label>
              );
            })}
          </div>
        </fieldset>
      ) : f.kind === "incremental" ? (
        <IncrementalEditor key={f.name} value={inc} onChange={(v) => { setInc(v); setTested(null); }} />
      ) : f.kind === "database" ? (
        <DatabaseEditor key={f.name} value={db} onChange={(v) => {
          // A replica reads only what changed, so it can sync often: start at every 15 minutes (until
          // the person picks a schedule themselves); live connections only check structure
          if (v.mode !== db.mode && !editSchedule) setSchedule(v.mode === "replica" ? { type: "interval", hours: 1, minutes: 15 } : { type: "interval", hours: 6 });
          if (v.mode === "live" && schedule.type === "interval" && schedule.minutes) setSchedule({ type: "interval", hours: 1 });
          setDb(v); setTested(null);
        }} />
      ) : f.kind === "sheet_tabs" ? (
        <SheetTabsPicker key={f.name} url={values.url ?? ""} account={values.service_account ?? ""}
          value={tabs} onChange={(v) => { setTabs(v); setTested(null); }} />
      ) : f.kind === "request" ? (
        <RequestEditor key={f.name} value={req} onChange={(v) => { setReq(v); setTested(null); }}
          address={values.url ?? (values.base_url ? values.base_url.replace(/\/+$/, "") + ((values.routes ?? "").split("\n").map((r) => r.trim()).find((r) => r && !r.includes("{")) ?? "") : "")} />
      ) : f.kind === "service_account" ? (
        <SheetAccessPicker key={f.name} value={values[f.name] ?? ""} onChange={(v) => set(f.name, v)} />
      ) : f.kind === "lines" ? (
        <TextArea key={f.name} label={f.label} name={f.name} placeholder={f.placeholder} hint={f.help}
          required={f.required} spellCheck={false} autoComplete="off" rows={4}
          value={values[f.name] ?? ""} onChange={(e) => set(f.name, e.target.value)} />
      ) : (
        // API keys are masked text, not type="password": browsers treat "address + password" as a sign-in
        // form and autofill the person's saved login into it. data-*-ignore covers password managers.
        <Field key={f.name} label={f.label + (f.required ? "" : " (optional)")} name={`cfg_${f.name}`}
          type={f.kind === "url" ? "url" : "text"} autoComplete="off" spellCheck={false}
          className={f.kind === "secret" ? "[-webkit-text-security:disc]" : undefined}
          data-1p-ignore data-lpignore="true" data-bwignore data-form-type="other"
          placeholder={f.placeholder} hint={f.help} required={f.required}
          value={values[f.name] ?? ""} onChange={(e) => set(f.name, e.target.value)} />
      ))}

      <Field label="Name (optional)" name="name" placeholder={isDatabase ? (db.database || connector.title) : connector.title} value={name}
        onChange={(e) => setName(e.target.value)} hint="Shown on your dashboards, e.g. “Branch sales”." />

      {editSchedule ? (
        <ScheduleEditor value={schedule} onChange={setSchedule} timezone={tz} minutes={isDatabase && db.mode === "replica"} />
      ) : (
        <p className="text-sm text-muted">
          {isDatabase && db.mode === "live" ? "Checks for new tables and columns" : "Keeps itself up to date"}: <span className="text-foreground">{describeSchedule(schedule).toLowerCase()}</span>.{" "}
          <button type="button" onClick={() => setEditSchedule(true)} className="font-medium text-accent hover:underline">Change</button>
        </p>
      )}

      {isPayments ? (
        <Alert tone="warn">
          {connector.title} doesn&apos;t offer read-only keys, so this secret key could also move money. pamoq only ever sends GET requests, only to {connector.title}&apos;s own API, and keeps the key encrypted; it&apos;s never shown again.
          {" "}<a className="underline" href="/docs/payments#security" target="_blank" rel="noopener noreferrer">How the key is protected</a>
        </Alert>
      ) : isDatabase ? (
        <p className="text-xs text-muted">The password and certificates are encrypted and never shown again. pamoq only ever reads: see <a className="underline" href="/docs/databases#security" target="_blank" rel="noopener noreferrer">how your database is protected</a>.</p>
      ) : connector.fields.some((f) => f.kind === "secret" || f.kind === "request") && (
        <p className="text-xs text-muted">Keys are encrypted and never shown again. Use a read-only key where the tool offers one.</p>
      )}
      <Feedback show={!!tested}>{tested}</Feedback>
      {error && <Alert>{error}</Alert>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={busy !== null} className="px-6">{busy === "save" && <Spinner />} Connect and build dashboard</Button>
        <Button type="button" variant="secondary" onClick={test} disabled={busy !== null}>
          {busy === "test" && <Spinner />} Test first
        </Button>
      </div>
    </form>
  );
}
