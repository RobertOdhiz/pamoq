"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { Alert, Button, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { forgetSession } from "@/lib/use-session";

export function ConfirmEmailForm() {
  const router = useRouter();
  const token = useRef<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function confirm() {
    token.current ??= new URLSearchParams(window.location.hash.slice(1)).get("token");
    window.history.replaceState(null, "", window.location.pathname);
    if (!token.current || !/^[A-Za-z0-9_-]{43}$/.test(token.current)) {
      setError("This sign-in link is incomplete. Request a new link.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const { next } = await api<{ next: string }>("/auth/email/redeem", {
        method: "POST", body: JSON.stringify({ token: token.current }),
      });
      forgetSession();
      router.replace(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not confirm your email.");
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold tracking-tight">Confirm your email</h1>
        <p className="text-muted">Confirm to open your pamoq workspace or finish creating your account.</p>
      </div>
      {error && <Alert>{error}</Alert>}
      <Button type="button" className="py-3" disabled={busy} onClick={confirm}>
        {busy && <Spinner />} Continue to pamoq
      </Button>
      <Link href="/login" className="text-center text-sm font-medium text-accent hover:underline">Request a new link</Link>
    </div>
  );
}
