"use client";

import { useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, Mail } from "lucide-react";
import { useMe, useSetMe } from "@/components/session";
import { Alert, Button, ButtonLink, Spinner } from "@/components/ui";
import { ApiError, api, type Me } from "@/lib/api";
import { DASHBOARDS_PATH } from "@/lib/dashboards";
import { invitationPath, type WorkspaceInvitation } from "@/lib/invitations";
import { forgetSession } from "@/lib/use-session";

export function InvitationView({ id }: { id: string }) {
  const me = useMe();
  const setMe = useSetMe();
  const [invite, setInvite] = useState<WorkspaceInvitation | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);
  const endpoint = `/workspace/invitations/${id}`;

  useEffect(() => {
    let active = true;
    api<WorkspaceInvitation>(endpoint).then((info) => {
      if (active) setInvite(info);
    }).catch((err) => {
      if (!active) return;
      if (err instanceof ApiError && (err.status === 404 || err.status === 422)) setUnavailable(true);
      else setError(err instanceof Error ? err.message : "Could not load the invitation.");
    });
    return () => { active = false; };
  }, [endpoint, retry]);

  async function accept() {
    if (!invite || busy) return;
    setBusy(true);
    setError("");
    try {
      await api(`${endpoint}/accept`, { method: "POST" });
      setInvite({ ...invite, status: "accepted", expires_at: null });
      void api<Me>("/auth/me").then(setMe).catch(() => {});
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setInvite(null);
        setRetry((value) => value + 1);
      } else setError(err instanceof Error ? err.message : "Could not accept the invitation.");
    } finally {
      setBusy(false);
    }
  }

  async function openWorkspace() {
    if (!invite || busy) return;
    setBusy(true);
    setError("");
    try {
      await api("/workspace/active", { method: "PUT", body: JSON.stringify({ workspace_id: invite.workspace_id }) });
      window.location.assign(new URL(DASHBOARDS_PATH, window.location.origin));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open the workspace.");
      setBusy(false);
    }
  }

  async function useAnotherAccount() {
    setBusy(true);
    setError("");
    try {
      await api("/auth/logout", { method: "POST" });
      forgetSession();
      window.location.assign(new URL(`/login?next=${encodeURIComponent(invitationPath(id))}`, window.location.origin));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign out.");
      setBusy(false);
    }
  }

  const accepted = invite?.status === "accepted";
  const heading = unavailable ? "Invitation unavailable" : accepted ? "Invitation accepted" : "Workspace invitation";
  return (
    <section className="mx-auto mt-2 flex w-full max-w-lg flex-col gap-5 rounded-2xl border border-line bg-surface p-5 sm:mt-8 sm:p-8" aria-labelledby="invitation-heading">
      <span className={`flex size-11 items-center justify-center rounded-xl ${accepted ? "bg-ok/10 text-ok" : "bg-accent/10 text-accent"}`}>
        {accepted ? <CheckCircle2 className="size-6" aria-hidden /> : <Mail className="size-5" aria-hidden />}
      </span>
      <div className="space-y-2" aria-live="polite">
        <h1 id="invitation-heading" className="text-2xl font-semibold tracking-tight">{heading}</h1>
        {invite && (
          <>
            <p className="text-muted">{accepted ? "You joined" : "You’ve been invited to join"} <strong className="font-semibold text-foreground">{invite.workspace}</strong> as a member.</p>
            <p className="text-sm text-muted">Members can use the workspace’s data, dashboards, and analysis tools. Workspace owners manage connections and membership.</p>
            {accepted && invite.workspace_id !== me.workspace_id && <p className="text-sm text-muted">You can open this workspace now or switch to it later from the workspace menu.</p>}
            {!accepted && invite.expires_at && <p className="text-sm text-muted">Expires {new Date(invite.expires_at).toLocaleDateString()}.</p>}
          </>
        )}
        {unavailable && <p className="text-sm text-muted">This invitation may have expired, been cancelled, or been sent to a different email address. You’re signed in as <strong className="break-all font-medium text-foreground">{me.email}</strong>.</p>}
        {!invite && !unavailable && !error && <p role="status" className="flex items-center gap-2 text-sm text-muted"><Spinner /> Loading invitation…</p>}
      </div>
      {error && <Alert>{error}</Alert>}
      <div className="flex flex-wrap items-center gap-2">
        {invite && (accepted
          ? invite.workspace_id === me.workspace_id
            ? <ButtonLink href={DASHBOARDS_PATH}>Open dashboards <ArrowRight className="size-4" aria-hidden /></ButtonLink>
            : <Button disabled={busy} onClick={openWorkspace}>{busy && <Spinner />} Open workspace <ArrowRight className="size-4" aria-hidden /></Button>
          : <Button disabled={busy} onClick={accept}>{busy && <Spinner />} Accept invitation</Button>)}
        {unavailable && <Button variant="secondary" disabled={busy} onClick={useAnotherAccount}>Use a different account</Button>}
        {!invite && !unavailable && error && <Button variant="secondary" onClick={() => { setError(""); setRetry((value) => value + 1); }}>Try again</Button>}
        {(!accepted || invite?.workspace_id !== me.workspace_id) && <ButtonLink href={DASHBOARDS_PATH} variant="ghost">
          {accepted ? "Stay in current workspace" : "Back to my workspace"}
        </ButtonLink>}
      </div>
    </section>
  );
}
