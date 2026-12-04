"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { Avatar } from "@/components/account-menu";
import { PasswordField } from "@/components/auth/password-field";
import { Feedback } from "@/components/feedback";
import { useMe, useSetMe } from "@/components/session";
import { Alert, Button, Field, Spinner } from "@/components/ui";

type Msg = { ok: boolean; text: string } | null;

export function ProfileSettings() {
  const me = useMe();
  const setMe = useSetMe();
  const [name, setName] = useState(me.name);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);
  const dirty = name.trim() !== me.name && name.trim().length > 0;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setMsg(null);
    try {
      const a = await api<{ name: string }>("/account", { method: "PATCH", body: JSON.stringify({ name: name.trim() }) });
      setMe({ ...me, name: a.name });
      setMsg({ ok: true, text: "Saved." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Could not save" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-4 rounded-xl border border-line bg-surface p-5">
      <div className="flex items-center gap-3">
        <Avatar me={{ ...me, name: name || me.name }} className="h-12 w-12 text-base" />
        <div className="min-w-0 text-sm">
          <p className="truncate font-medium">{me.email}</p>
          <p className="text-muted">Your email is how you sign in. It can&apos;t be changed yet.</p>
        </div>
      </div>
      <Field label="Name" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} autoComplete="name" required />
      <Feedback show={!!msg?.ok}>{msg?.text}</Feedback>
      {msg && !msg.ok && <Alert>{msg.text}</Alert>}
      <div><Button type="submit" disabled={busy || !dirty}>{busy && <Spinner />} Save</Button></div>
    </form>
  );
}

export function PasswordSettings({ hasPassword = true }: { hasPassword?: boolean }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setMsg(null);
    try {
      await api("/account/password", { method: "POST", body: JSON.stringify({ current, new: next }) });
      setCurrent(""); setNext("");
      setMsg({ ok: true, text: hasPassword ? "Password changed. Other devices were signed out." : "Password set. You can now also sign in with your email." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Could not change the password" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-4 rounded-xl border border-line bg-surface p-5">
      {hasPassword ? (
        <PasswordField label="Current password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" required />
      ) : (
        <p className="text-sm text-muted">You sign in with Google. Set a password to also sign in with your email address.</p>
      )}
      <PasswordField label="New password" hint="At least 12 characters. A short phrase is easiest to remember." value={next}
        onChange={(e) => setNext(e.target.value)} autoComplete="new-password" required minLength={12} />
      <Feedback show={!!msg?.ok}>{msg?.text}</Feedback>
      {msg && !msg.ok && <Alert>{msg.text}</Alert>}
      <div><Button type="submit" disabled={busy || (hasPassword && !current) || next.length < 12}>{busy && <Spinner />} {hasPassword ? "Change password" : "Set password"}</Button></div>
    </form>
  );
}
