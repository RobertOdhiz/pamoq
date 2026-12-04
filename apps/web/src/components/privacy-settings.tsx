"use client";

import { Download, Globe2, LogOut, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { countryName } from "@/lib/countries";
import { Alert, Button, Spinner } from "@/components/ui";

type Account = {
  name: string; email: string; country: string | null; created_at: string; data_region: string;
  consent: { terms_version: string | null; terms_accepted_at: string | null; privacy_version: string | null;
    current_terms_version: string; current_privacy_version: string };
};

function Row({ icon: Icon, title, children }: { icon: typeof Globe2; title: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-4 px-5 py-4">
      <Icon className="mt-0.5 h-5 w-5 shrink-0 text-accent" />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="font-medium">{title}</span>
        <div className="text-sm text-muted">{children}</div>
      </div>
    </div>
  );
}

export function PrivacySettings() {
  const router = useRouter();
  const [account, setAccount] = useState<Account | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState<null | "delete" | "logout">(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api<Account>("/account").then(setAccount).catch(() => {}); }, []);

  async function signOutEverywhere() {
    setBusy("logout");
    await api("/auth/logout-everywhere", { method: "POST" }).catch(() => {});
    router.replace("/login");
  }

  async function deleteAccount() {
    setBusy("delete"); setError(null);
    try {
      await api("/account", { method: "DELETE", body: JSON.stringify({ confirm_email: typed }) });
      router.replace("/login?deleted=1");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not delete the account");
      setBusy(null);
    }
  }

  if (!account) return <Spinner className="text-muted" />;
  const c = account.consent;
  const accepted = c.terms_accepted_at ? new Date(c.terms_accepted_at).toLocaleDateString(undefined, { dateStyle: "long" }) : null;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col divide-y divide-line rounded-xl border border-line bg-surface">
        <Row icon={Globe2} title="Where your data is stored">
          {account.data_region}. Your workspace&apos;s data is kept in its own isolated space.
          {account.country && <> Your country is set to <span className="text-foreground">{countryName(account.country)}</span>.</>}
        </Row>
        <Row icon={ShieldCheck} title="What you agreed to">
          {accepted
            ? <>Terms of use (version {c.terms_version}) and Privacy policy (version {c.privacy_version}), accepted on {accepted}.</>
            : <>Your account was created before consent records were kept.</>}{" "}
          Read the <Link href="/terms" className="text-accent hover:underline">Terms</Link>, <Link href="/privacy" className="text-accent hover:underline">Privacy policy</Link> or <Link href="/cookies" className="text-accent hover:underline">Cookie policy</Link>.
        </Row>
        <Row icon={Download} title="Download your data">
          <span className="mb-2 block">A file with your account, the workspace you own, connections (without keys), datasets and questions. Each dataset&apos;s rows can be downloaded from its page.</span>
          <a href="/api/v1/account/export" download className="inline-flex items-center gap-2 rounded-lg border border-line px-3 py-1.5 text-sm font-medium text-foreground hover:bg-background">
            <Download className="h-4 w-4" /> Download my data
          </a>
        </Row>
        <Row icon={LogOut} title="Signed-in devices">
          <span className="mb-2 block">Signed in somewhere you shouldn&apos;t be? Sign out of every browser and device at once.</span>
          <Button variant="secondary" onClick={signOutEverywhere} disabled={busy !== null}>{busy === "logout" && <Spinner />} Sign out everywhere</Button>
        </Row>
      </div>

      <div className="flex flex-col gap-3 rounded-xl border border-bad/40 p-5">
        <div className="flex flex-col gap-1">
          <span className="font-medium text-bad">Delete account</span>
          <span className="text-sm text-muted">Permanently deletes your account and the workspace you own, including its data and connections. You lose access to shared workspaces. This can&apos;t be undone.</span>
        </div>
        {confirming ? (
          <div className="flex flex-col gap-3">
            <label className="flex flex-col gap-1.5 text-sm">
              <span>Type <strong>{account.email}</strong> to confirm</span>
              <input value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false}
                className="rounded-lg border border-line bg-surface px-3 py-2 text-base outline-none focus:border-bad" />
            </label>
            {error && <Alert>{error}</Alert>}
            <div className="flex gap-2">
              <Button className="bg-bad" onClick={deleteAccount} disabled={busy !== null || typed.trim().toLowerCase() !== account.email}>
                {busy === "delete" && <Spinner />} Delete everything
              </Button>
              <Button variant="ghost" onClick={() => { setConfirming(false); setTyped(""); }}>Cancel</Button>
            </div>
          </div>
        ) : (
          <div><Button variant="secondary" className="text-bad" onClick={() => setConfirming(true)}>Delete my account…</Button></div>
        )}
      </div>
    </div>
  );
}
