"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { TERMS_VERSION } from "@/lib/legal";
import { useRedirectIfSignedIn } from "@/lib/use-session";
import { DeletedNotice } from "@/components/auth/deleted-notice";
import { GoogleButton, googleError } from "@/components/auth/google-button";
import { TermsCheckbox } from "@/components/auth/terms-checkbox";
import { Alert, Button, Field, Spinner } from "@/components/ui";

function safeNext(raw: string | null): string {
  return raw && /^\/app(\/[\w\-/]*)?(#[\w-]*)?$/.test(raw) ? raw : "/app";
}

export function LoginForm({ signup = false }: { signup?: boolean }) {
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [error, setError] = useState<string | null>(() => googleError(params.get("error")));
  const [accepted, setAccepted] = useState(false);
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  useRedirectIfSignedIn(next);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accepted) return;
    setBusy(true);
    setError(null);
    try {
      await api("/auth/email/start", {
        method: "POST",
        body: JSON.stringify({ email, next, accept_terms: true, terms_version: TERMS_VERSION }),
      });
      setSent(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send a sign-in link.");
    } finally {
      setBusy(false);
    }
  }

  if (sent) return (
    <div className="flex flex-col gap-4">
      <div role="status" className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold tracking-tight">Check your inbox</h1>
        <p className="text-muted">We sent a one-time link to <span className="text-foreground">{email}</span>. It expires in 15 minutes.</p>
      </div>
      <Button variant="secondary" type="button" onClick={() => setSent(false)}>Use another email or resend</Button>
    </div>
  );

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-6">
      <DeletedNotice />
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">{signup ? "Create your account" : "Welcome back"}</h1>
        <p className="text-muted">{signup ? "Set up your pamoq workspace." : "Sign in to your workspace."}</p>
      </div>
      <TermsCheckbox accepted={accepted} onChange={setAccepted} />
      <GoogleButton next={next} disabled={!accepted || busy} />
      <div className="flex flex-col gap-3">
        <Field label="Email" name="email" type="email" autoComplete="email" inputMode="email"
          required maxLength={254} value={email} onChange={(event) => setEmail(event.target.value)} />
        <Button type="submit" disabled={!accepted || !email.trim() || busy} className="py-3">
          {busy && <Spinner />} Continue with email
        </Button>
      </div>
      {error && <Alert>{error}</Alert>}
      <p className="text-center text-sm text-muted">
        {signup ? "Already have an account? " : "New to pamoq? "}
        <Link href={{ pathname: signup ? "/login" : "/signup", query: next === "/app" ? undefined : { next } }} className="font-medium text-accent hover:underline">
          {signup ? "Sign in" : "Create an account"}
        </Link>
      </p>
    </form>
  );
}
