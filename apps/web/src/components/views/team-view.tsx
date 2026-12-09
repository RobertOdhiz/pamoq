"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Clock3, Copy, Mail, ShieldCheck, Users } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { useMe, useSetMe } from "@/components/session";
import { Alert, Button, ButtonLink, Field, Spinner } from "@/components/ui";
import { api, type Me } from "@/lib/api";
import { invitationPath } from "@/lib/invitations";

type Team = {
  members: { id: string; name: string; email: string; owned: boolean }[];
  incoming: { id: string; workspace: string; expires_at: string }[];
  sent: { id: string; email: string; expires_at: string }[];
};

export function TeamView() {
  const me = useMe();
  const setMe = useSetMe();
  const [team, setTeam] = useState<Team | null>(null);
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [latestLink, setLatestLink] = useState("");
  const [error, setError] = useState("");
  const [removeId, setRemoveId] = useState<string | null>(null);
  const owner = me.workspace_role === "owner";

  useEffect(() => {
    api<Team>("/workspace/team").then(setTeam).catch((e) => setError(e.message));
  }, []);

  async function update(path: string, init: RequestInit, message: string) {
    setBusy(true);
    setNotice("");
    setLatestLink("");
    setError("");
    try {
      const result = await api<{ email_sent: boolean; url: string } | undefined>(path, init);
      const [updated, session] = await Promise.all([api<Team>("/workspace/team"), api<Me>("/auth/me")]);
      setTeam(updated);
      setMe(session);
      if (result) setLatestLink(result.url);
      setNotice(result && !result.email_sent
        ? "Invitation ready to share."
        : message);
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not update the team.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function invite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (await update("/workspace/invitations", { method: "POST", body: JSON.stringify({ email }) },
      "Invitation emailed.")) setEmail("");
  }

  async function copyInvitation(path: string) {
    const url = new URL(path, window.location.origin).href;
    try {
      await navigator.clipboard.writeText(url);
      setNotice("Invitation link copied.");
    } catch {
      setNotice(`Share this invitation link with the recipient: ${url}`);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Team" description={`Manage access to ${me.workspace}.`} />
      {error && <Alert>{error}</Alert>}
      {notice && <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-ok/30 bg-ok/5 px-4 py-2 text-sm">
        <p role="status" className="min-w-0 break-words">{notice}</p>
        {latestLink && <Button type="button" variant="ghost" onClick={() => void copyInvitation(latestLink)}>
          <Copy className="size-4" aria-hidden /> Copy link
        </Button>}
      </div>}
      {!team && !error && <Spinner />}
      {team && (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-line bg-surface p-4"><Users className="h-4 w-4 text-muted" aria-hidden /><p className="mt-3 text-2xl font-semibold tabular-nums">{team.members.length}</p><p className="text-xs text-muted">Members</p></div>
            <div className="rounded-xl border border-line bg-surface p-4"><Mail className="h-4 w-4 text-muted" aria-hidden /><p className="mt-3 text-2xl font-semibold tabular-nums">{team.sent.length}</p><p className="text-xs text-muted">Sent invitations</p></div>
            <div className={`rounded-xl border p-4 ${team.incoming.length ? "border-accent/40 bg-accent/5" : "border-line bg-surface"}`}><Clock3 className="h-4 w-4 text-muted" aria-hidden /><p className="mt-3 text-2xl font-semibold tabular-nums">{team.incoming.length}</p><p className="text-xs text-muted">Invitations to you</p></div>
          </div>
          {team.incoming.length > 0 && <section id="invitations" className="rounded-2xl border border-accent/30 bg-accent/5 p-4 sm:p-5"><h2 className="font-semibold">Invitations to you</h2><p className="mb-4 mt-1 text-sm text-muted">Accept to join another workspace, or decline to clear an invitation.</p><div className="flex flex-col gap-2">{team.incoming.map((item) => (
              <div key={item.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface p-3">
                <div><p className="min-w-0 break-words font-medium">{item.workspace}</p><p className="text-xs text-muted">Expires {new Date(item.expires_at).toLocaleDateString()}</p></div>
                <div className="flex flex-wrap gap-2">
                  <ButtonLink href={invitationPath(item.id)}>Review invitation</ButtonLink>
                  <Button variant="secondary" disabled={busy} onClick={() => void update(
                    `/workspace/invitations/${item.id}`, { method: "DELETE" }, "Invitation declined.",
                  )}>Decline</Button>
                </div>
              </div>
            ))}</div></section>}
          <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.5fr)_minmax(18rem,1fr)]">
          <section id="members" className="overflow-hidden rounded-2xl border border-line bg-surface"><div className="border-b border-line p-4 sm:p-5"><h2 className="font-semibold">Members</h2><p className="mt-1 text-sm text-muted">People who can access this workspace.</p></div>
            <ul className="divide-y divide-line px-4 sm:px-5">
              {team.members.map((member) => (
                <li key={member.id} className="flex flex-wrap items-center justify-between gap-3 py-4">
                  <div className="min-w-0 break-words text-sm">
                    <p className="font-semibold">{member.name}</p>
                    <p className="text-muted">{member.email}</p>
                  </div>
                  {member.owned && <span className="inline-flex items-center gap-1 rounded-full bg-accent/10 px-2.5 py-1 text-xs font-medium text-accent"><ShieldCheck className="h-3.5 w-3.5" aria-hidden />Owner</span>}
                  {owner && !member.owned && (
                    removeId === member.id ? <span className="flex flex-wrap items-center gap-2 text-xs"><span>Remove this member?</span><Button variant="secondary" className="text-bad" disabled={busy} onClick={() => { void update(`/workspace/members/${member.id}`, { method: "DELETE" }, "Member removed.").then((ok) => { if (ok) setRemoveId(null); }); }}>Remove</Button><Button variant="ghost" onClick={() => setRemoveId(null)}>Keep</Button></span> : <Button variant="ghost" disabled={busy} onClick={() => setRemoveId(member.id)}>Remove</Button>
                  )}
                </li>
              ))}
            </ul>
          </section>
          {owner && (
            <section id="send-invitation" className="rounded-2xl border border-line bg-surface p-4 sm:p-5"><h2 className="font-semibold">Invite someone</h2><p className="mt-1 text-sm text-muted">Send an invitation to their email address.</p>
              <form onSubmit={invite} className="mt-4 flex flex-col items-start gap-3">
                <div className="w-full">
                  <Field label="Email address" type="email" maxLength={254} required value={email}
                    onChange={(event) => setEmail(event.target.value)} />
                </div>
                <Button type="submit" disabled={busy || !email.trim()}>Send invitation</Button>
              </form>
              {team.sent.length > 0 && (
                <details className="mt-5 border-t border-line pt-4"><summary className="cursor-pointer text-sm font-medium">Pending invitations · {team.sent.length}</summary><ul className="mt-3 divide-y divide-line text-sm">
                  {team.sent.map((item) => (
                    <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                      <span className="min-w-0 break-all">{item.email}<span className="block text-xs text-muted">Expires {new Date(item.expires_at).toLocaleDateString()}</span></span>
                      <span className="flex flex-wrap gap-1">
                        <Button variant="ghost" className="px-2" onClick={() => void copyInvitation(invitationPath(item.id))}>Copy link</Button>
                        <Button variant="ghost" className="px-2" disabled={busy} onClick={() => void update(
                          `/workspace/invitations/${item.id}`, { method: "DELETE" }, "Invitation cancelled.",
                        )}>Cancel invitation</Button>
                      </span>
                    </li>
                  ))}
                </ul></details>
              )}
            </section>
          )}
          </div>
        </>
      )}
    </div>
  );
}
