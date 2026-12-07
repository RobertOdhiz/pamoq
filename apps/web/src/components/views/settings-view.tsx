"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type Connection, type Schedule, type ServiceAccount, type Workspace } from "@/lib/api";
import { PageHeader, Section } from "@/components/page-header";
import { ModelConnections } from "@/components/model-connections";
import { PrivacySettings } from "@/components/privacy-settings";
import { PasswordSettings, ProfileSettings } from "@/components/profile-settings";
import { useMe, useSetMe } from "@/components/session";
import { ServiceAccountList } from "@/components/service-accounts";
import { ScheduleEditor } from "@/components/schedule-editor";
import { Feedback } from "@/components/feedback";
import { Alert, Button, Skeleton, Spinner } from "@/components/ui";
import { formatWhen } from "@/lib/format";

function browserZone(): string {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone; } catch { return "UTC"; }
}

const SECTIONS = [
  { id: "profile", label: "Profile" },
  { id: "password", label: "Password" },
  { id: "workspace", label: "Workspace" },
  { id: "ai-providers", label: "AI providers" },
  { id: "google", label: "Google access" },
  { id: "sync", label: "Sync schedules" },
  { id: "privacy", label: "Privacy & data" },
];

export function SettingsView() {
  const me = useMe();
  const setMe = useSetMe();
  const owner = me.workspace_role === "owner";
  const [ws, setWs] = useState<Workspace | null>(null);
  const [zones, setZones] = useState<string[]>([]);
  const [connections, setConnections] = useState<Connection[] | null>(null);
  const [accounts, setAccounts] = useState<ServiceAccount[]>([]);

  const [passwordAuthEnabled, setPasswordAuthEnabled] = useState(false);
  const [hasPassword, setHasPassword] = useState(true);
  const loadAccounts = () => api<ServiceAccount[]>("/google/service-accounts").then(setAccounts).catch(() => {});

  useEffect(() => {
    api<Workspace>("/workspace").then(setWs).catch(() => {});
    if (owner) {
      api<string[]>("/workspace/timezones").then(setZones).catch(() => {});
      api<Connection[]>("/connections").then(setConnections).catch(() => setConnections([]));
      api<ServiceAccount[]>("/google/service-accounts").then(setAccounts).catch(() => {});
    }
    api<{ has_password: boolean; password_auth_enabled: boolean }>("/account").then((a) => {
      setHasPassword(a.has_password);
      setPasswordAuthEnabled(a.password_auth_enabled);
    }).catch(() => {});
  }, [owner]);

  // Sections render after data loads, so honour links like /app/settings#privacy once they exist
  useEffect(() => {
    const id = window.location.hash.slice(1);
    if (ws && id) document.getElementById(id)?.scrollIntoView({ block: "start" });
  }, [ws]);

  if (!ws) return (
    <div role="status" aria-label="Loading settings" className="flex flex-col gap-8">
      <div className="flex flex-col gap-2"><Skeleton className="h-7 w-40" /><Skeleton className="h-3 w-96 max-w-full" /></div>
      <Skeleton className="h-48 w-full max-w-3xl rounded-2xl" />
    </div>
  );

  return (
    <div className="flex flex-col gap-8">
      <PageHeader title="Settings" description="Your profile and workspace-wide options. Each connection's own options live on the Connections page." />
      <div className="grid gap-8 lg:grid-cols-[12rem_minmax(0,1fr)] lg:gap-12">
      <nav aria-label="Settings sections" className="flex flex-wrap gap-2 lg:sticky lg:top-6 lg:flex-col lg:gap-1 lg:self-start">
        {SECTIONS.filter((s) => (s.id !== "password" || passwordAuthEnabled) &&
          (owner || !["ai-providers", "google", "sync"].includes(s.id))).map((s) => (
          <a key={s.id} href={`#${s.id}`}
            className="rounded-full border border-line px-3 py-1 text-sm hover:border-accent/60 lg:rounded-lg lg:border-0 lg:px-3 lg:py-2 lg:text-muted lg:hover:bg-surface lg:hover:text-foreground">
            {s.label}
          </a>
        ))}
      </nav>
      <div className="flex max-w-3xl flex-col gap-12">

      <Section id="profile" title="Profile" description="How you appear in pamoq.">
        <ProfileSettings />
      </Section>

      {passwordAuthEnabled && (
        <Section id="password" title="Password" description="Changing it signs you out on every other device.">
          <PasswordSettings key={String(hasPassword)} hasPassword={hasPassword} />
        </Section>
      )}

      <Section id="workspace" title="Workspace" description="Your workspace name, and the time zone sync times use.">
        {owner ? <WorkspaceSettings ws={ws} zones={zones} onSaved={(w) => {
          setWs(w);
          setMe({ ...me, workspace: w.name, workspaces: me.workspaces.map((workspace) =>
            workspace.id === me.workspace_id ? { ...workspace, name: w.name } : workspace) });
          api<Connection[]>("/connections").then(setConnections).catch(() => {});
        }} /> : <p className="text-sm text-muted">{ws.name} · {ws.timezone}</p>}
        <Link href="/app/team" className="text-sm font-medium text-accent hover:underline">Workspace team and invitations</Link>
      </Section>

      {owner && <>
      <Section id="ai-providers" title="AI providers" description="Choose which provider handles analysis for your workspace.">
        <ModelConnections />
      </Section>

      <Section id="google" title="Google access"
        description="Service accounts let pamoq read private Google Sheets. Share a sheet with one of these emails instead of making it public.">
        <ServiceAccountList accounts={accounts} onChange={loadAccounts} />
      </Section>

      <Section id="sync" title="Sync schedules" description="How often each connection refreshes, and when. Also editable on each connection.">
        {connections === null ? <Spinner className="text-muted" /> : connections.length === 0 ? (
          <p className="text-sm text-muted">
            No connections yet. <Link href="/app/new?source=google_sheets" className="text-accent hover:underline">Connect a tool</Link> first.
          </p>
        ) : connections.map((c) => (
          <ConnectionSchedule key={c.id} c={c} tz={ws.timezone}
            onSaved={(u) => setConnections((cs) => cs!.map((x) => (x.id === u.id ? u : x)))} />
        ))}
      </Section>

      </>}

      <Section id="privacy" title="Privacy & data" description="Where your data lives, what you agreed to, and your rights over it.">
        <PrivacySettings />
      </Section>
      </div>
      </div>
    </div>
  );
}

function WorkspaceSettings({ ws, zones, onSaved }: { ws: Workspace; zones: string[]; onSaved: (w: Workspace) => void }) {
  const [name, setName] = useState(ws.name);
  const [tz, setTz] = useState(ws.timezone);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const local = browserZone();
  const dirty = name.trim() !== ws.name || tz !== ws.timezone;

  async function save() {
    setBusy(true); setMsg(null);
    try {
      const w = await api<Workspace>("/workspace", { method: "PATCH", body: JSON.stringify({ name: name.trim(), timezone: tz }) });
      onSaved(w);
      setMsg({ ok: true, text: "Saved." });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : "Could not save" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-4 rounded-xl border border-line bg-surface p-5">
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="font-medium">Workspace name</span>
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100}
          className="rounded-lg border border-line bg-background px-3 py-2.5 text-base outline-none focus:border-accent focus:ring-2 focus:ring-accent/20" />
        <span className="text-xs text-muted">This name is shown to everyone in the workspace.</span>
      </label>
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="font-medium">Time zone</span>
        <select value={tz} onChange={(e) => setTz(e.target.value)}
          className="rounded-lg border border-line bg-background px-3 py-2.5 text-base">
          {[...new Set(["UTC", ...zones])].map((z) => <option key={z} value={z}>{z.replace(/_/g, " ")}</option>)}
        </select>
        <span className="text-muted">
          Sync times like “08:00” use this time zone.
          {local !== tz && (
            <> <button type="button" onClick={() => setTz(local)} className="font-medium text-accent hover:underline">
              Use mine ({local.replace(/_/g, " ")})
            </button></>
          )}
        </span>
      </label>
      <Feedback show={!!msg?.ok}>{msg?.text}</Feedback>
      {msg && !msg.ok && <Alert>{msg.text}</Alert>}
      <div><Button onClick={save} disabled={busy || !dirty || !name.trim()}>{busy && <Spinner />} Save changes</Button></div>
    </div>
  );
}

function ConnectionSchedule({ c, tz, onSaved }: { c: Connection; tz: string; onSaved: (c: Connection) => void }) {
  const [draft, setDraft] = useState<Schedule>(c.schedule);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const dirty = JSON.stringify(draft) !== JSON.stringify(c.schedule);

  async function save() {
    setBusy(true); setMsg(null);
    try {
      const u = await api<Connection>(`/connections/${c.id}`, { method: "PATCH", body: JSON.stringify({ schedule: draft }) });
      onSaved(u);
      setDraft(u.schedule);
      setMsg({ ok: true, text: "Saved." });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : "Could not save" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <article id={c.id} className="flex scroll-mt-24 flex-col gap-4 rounded-xl border border-line bg-surface p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-medium">{c.name}</h3>
        <span className="text-sm text-muted">
          Next sync: <span className="text-foreground">{c.next_sync_at ? formatWhen(c.next_sync_at, tz) : "not scheduled"}</span>
        </span>
      </div>
      <ScheduleEditor value={draft} onChange={(s) => { setDraft(s); setMsg(null); }} timezone={tz} />
      <Feedback show={!!msg?.ok}>{msg?.text}</Feedback>
      {msg && !msg.ok && <Alert>{msg.text}</Alert>}
      <div className="flex gap-2">
        <Button onClick={save} disabled={busy || !dirty}>{busy && <Spinner />} Save schedule</Button>
        {dirty && <Button variant="ghost" onClick={() => setDraft(c.schedule)}>Undo changes</Button>}
      </div>
    </article>
  );
}
