"use client";

import { Globe2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { forgetSession } from "@/lib/use-session";
import { CountrySelect } from "@/components/country-select";
import { DATA_REGION, TERMS_VERSION } from "@/lib/legal";
import { TermsCheckbox } from "@/components/auth/terms-checkbox";
import { Alert, Button, Field, Spinner } from "@/components/ui";

export function FinishSignupForm({ method }: { method: "google" | "email" }) {
  const router = useRouter();
  const [who, setWho] = useState<{ email: string; name: string } | null>(null);
  const [expired, setExpired] = useState(false);
  const [name, setName] = useState("");
  const [workspace, setWorkspace] = useState("");
  const [country, setCountry] = useState("");
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<{ email: string; name: string }>(`/auth/${method}/pending`).then(setWho).catch(() => setExpired(true));
  }, [method]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!country) return setError("Choose your country.");
    if (!accepted) return setError("Please accept the Terms of use to continue.");
    setBusy(true); setError(null);
    try {
      const { next } = await api<{ next: string }>(`/auth/${method}/complete`, { method: "POST", body: JSON.stringify({
        ...(method === "email" ? { name } : {}), workspace: workspace || undefined, country, accept_terms: true, terms_version: TERMS_VERSION,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone }) });
      forgetSession();
      router.replace(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      setBusy(false);
    }
  }

  if (expired) {
    return (
      <div className="flex flex-col gap-4">
        <h1 className="text-2xl font-semibold tracking-tight">This sign-up has expired</h1>
        <p className="text-muted">Return to sign-up to verify your email again.</p>
        <Link href="/signup" className="font-medium text-accent hover:underline">Start again</Link>
      </div>
    );
  }
  if (!who) return <Spinner className="mx-auto text-muted" />;

  return (
    <form onSubmit={submit} className="flex flex-col gap-7">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">Almost done{who.name && `, ${who.name.split(" ")[0]}`}</h1>
        <p className="text-muted">Your email <span className="text-foreground">{who.email}</span> is verified. Set up your workspace to finish.</p>
      </div>
      <div className="flex flex-col gap-4">
        {method === "email" && (
          <Field label="Name" name="name" autoComplete="name" required maxLength={100}
            value={name} onChange={(e) => setName(e.target.value)} />
        )}
        <Field label="Workspace name (optional)" name="organization" autoComplete="organization" maxLength={100}
          placeholder={who.name ? `${who.name.split(" ")[0]}'s workspace` : undefined} value={workspace} onChange={(e) => setWorkspace(e.target.value)}
          hint="Your company or team. You can change it later." />
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="font-medium">Country</span>
          <CountrySelect value={country} onChange={setCountry} guess />
          <span className="text-muted">Tells us which data-protection law applies to your data.</span>
        </label>
        <div className="flex gap-3 rounded-lg border border-line bg-surface p-3 text-sm">
          <Globe2 className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
          <span className="text-muted">Your data will be stored in <span className="text-foreground">{DATA_REGION}</span>, in a space only your workspace can read. You can export or delete it at any time.</span>
        </div>
        <TermsCheckbox accepted={accepted} onChange={setAccepted} />
      </div>
      {error && <Alert>{error}</Alert>}
      <Button type="submit" disabled={busy || !accepted} className="py-3">{busy && <Spinner />} Create account</Button>
    </form>
  );
}
