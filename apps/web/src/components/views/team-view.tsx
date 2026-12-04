"use client";

import { useEffect, useState, type FormEvent } from "react";
import { PageHeader, Section } from "@/components/page-header";
import { useMe, useSetMe } from "@/components/session";
import { Alert, Button, Field, Spinner } from "@/components/ui";
import { api, type Me } from "@/lib/api";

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
  const [error, setError] = useState("");
  const owner = me.workspace_role === "owner";

  useEffect(() => {
    api<Team>("/workspace/team").then(setTeam).catch((e) => setError(e.message));
  }, []);

  async function update(path: string, init: RequestInit, message: string) {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const result = await api<{ email_sent: boolean; url: string } | undefined>(path, init);
      const [updated, session] = await Promise.all([api<Team>("/workspace/team"), api<Me>("/auth/me")]);
      setTeam(updated);
      setMe(session);
      setNotice(result && !result.email_sent
        ? `Invitation saved. Share ${result.url} with the recipient so they can accept it.`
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

  return (
    <div className="flex max-w-3xl flex-col gap-8">
      <PageHeader title="Workspace team" description={me.workspace} />
      {error && <Alert>{error}</Alert>}
      {notice && <p role="status" className="break-words text-sm">{notice}</p>}
      {!team && !error && <Spinner />}
      {team && (
        <>
          <Section id="invitations" title="Invitations to you">
            {team.incoming.length === 0 && <p className="text-sm text-muted">No pending invitations.</p>}
            {team.incoming.map((item) => (
              <div key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line p-3">
                <p className="min-w-0 break-words font-medium">{item.workspace}</p>
                <div className="flex gap-2">
                  <Button disabled={busy} onClick={() => void update(
                    `/workspace/invitations/${item.id}/accept`, { method: "POST" },
                    "Invitation accepted. Select the workspace from the switcher to open it.",
                  )}>Accept</Button>
                  <Button variant="secondary" disabled={busy} onClick={() => void update(
                    `/workspace/invitations/${item.id}`, { method: "DELETE" }, "Invitation declined.",
                  )}>Decline</Button>
                </div>
              </div>
            ))}
          </Section>
          <Section id="members" title="Members">
            <ul className="divide-y divide-line rounded-xl border border-line bg-surface px-4">
              {team.members.map((member) => (
                <li key={member.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                  <div className="min-w-0 break-words text-sm">
                    <p className="font-medium">{member.name}</p>
                    <p className="text-muted">{member.email} · {member.owned ? "Owner" : "Member"}</p>
                  </div>
                  {owner && !member.owned && (
                    <Button variant="ghost" disabled={busy} onClick={() => {
                      if (window.confirm(`Remove ${member.name} from this workspace?`)) {
                        void update(`/workspace/members/${member.id}`, { method: "DELETE" }, "Member removed.");
                      }
                    }}>Remove</Button>
                  )}
                </li>
              ))}
            </ul>
          </Section>
          {owner && (
            <Section id="send-invitation" title="Invite someone">
              <form onSubmit={invite} className="flex flex-col items-start gap-3 rounded-xl border border-line bg-surface p-4">
                <div className="w-full">
                  <Field label="Email address" type="email" maxLength={254} required value={email}
                    onChange={(event) => setEmail(event.target.value)} />
                </div>
                <Button type="submit" disabled={busy || !email.trim()}>Send invitation</Button>
              </form>
              {team.sent.length > 0 && (
                <ul className="divide-y divide-line text-sm">
                  {team.sent.map((item) => (
                    <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                      <span className="min-w-0 break-all">{item.email}</span>
                      <Button variant="ghost" disabled={busy} onClick={() => void update(
                        `/workspace/invitations/${item.id}`, { method: "DELETE" }, "Invitation cancelled.",
                      )}>Cancel invitation</Button>
                    </li>
                  ))}
                </ul>
              )}
            </Section>
          )}
        </>
      )}
    </div>
  );
}
