"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Me } from "@/lib/api";

// For public pages: who's signed in, if anyone. One request per page load, shared by every caller.
// undefined = still checking, null = signed out.
let pending: Promise<Me | null> | null = null;

export function forgetSession() {
  pending = null;
}

export function useOptionalMe(): Me | null | undefined {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  useEffect(() => {
    pending ??= api<Me>("/auth/me").catch(() => null);
    let live = true;
    pending.then((m) => { if (live) setMe(m); });
    return () => { live = false; };
  }, []);
  return me;
}

// Sign-in and sign-up: someone who is already signed in goes straight to their workspace
export function useRedirectIfSignedIn(to: string) {
  const router = useRouter();
  const me = useOptionalMe();
  useEffect(() => {
    if (me) router.replace(to);
  }, [me, router, to]);
}
