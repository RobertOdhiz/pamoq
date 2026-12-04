"use client";

import Image from "next/image";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { TERMS_VERSION } from "@/lib/legal";
import { Button } from "@/components/ui";

const ERRORS: Record<string, string> = {
  google_cancelled: "Google sign-in was cancelled.",
  google_expired: "That sign-in took too long or was opened in another tab. Please try again.",
  google_failed: "Google couldn't confirm the sign-in. Please try again.",
  google_unverified: "Your Google account's email isn't verified yet. Verify it with Google, then try again.",
  google_mismatch: "This email is linked to a different Google account. Sign in with that one, or use Continue with email.",
};

export function googleError(code: string | null): string | null {
  return code ? ERRORS[code] ?? null : null;
}

// "Continue with Google", shown only when this server has Google sign-in set up. It's a plain link:
// the api sends the browser to Google, and Google sends it back to pamoq.
export function GoogleButton({ next = "/app", disabled }: { next?: string; disabled: boolean }) {
  const [enabled, setEnabled] = useState(false);
  useEffect(() => {
    api<{ enabled: boolean }>("/auth/google/config").then((c) => setEnabled(c.enabled)).catch(() => {});
  }, []);
  if (!enabled) return null;
  function continueWithGoogle() {
    const params = new URLSearchParams({ next, accept_terms: "true", terms_version: TERMS_VERSION });
    window.location.assign(new URL(`/api/v1/auth/google/start?${params}`, window.location.origin));
  }

  return (
    <div className="flex flex-col gap-4">
      <Button type="button" variant="secondary" disabled={disabled}
        className="py-3" onClick={continueWithGoogle}>
        <Image src="/google-g.png" width={18} height={18} alt="" className="rounded-sm bg-white object-contain" />
        Continue with Google
      </Button>
      <div className="flex items-center gap-3 text-xs text-muted" aria-hidden>
        <span className="h-px flex-1 bg-line" /> or <span className="h-px flex-1 bg-line" />
      </div>
    </div>
  );
}
