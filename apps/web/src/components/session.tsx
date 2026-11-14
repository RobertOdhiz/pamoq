"use client";

import { useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, type Me } from "@/lib/api";
import { Button, Logo, Spinner } from "@/components/ui";

const SessionContext = createContext<Me | null>(null);

export function useMe(): Me {
  const me = useContext(SessionContext);
  if (!me) throw new Error("useMe must be used inside <SessionShell>");
  return me;
}

// Wraps every signed-in page: loads the user, redirects to /login if not signed in.
export function SessionShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Me>("/auth/me")
      .then(setMe)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) router.replace("/login");
        else setError(e.message);
      });
  }, [router]);

  async function signOut() {
    await api("/auth/logout", { method: "POST" }).catch(() => {});
    router.replace("/login");
  }

  if (!me) {
    return (
      <div className="flex flex-1 items-center justify-center gap-3 text-muted">
        {error ?? (<><Spinner /> Loading your workspace…</>)}
      </div>
    );
  }

  return (
    <SessionContext.Provider value={me}>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-8">
          <div className="flex min-w-0 items-center gap-4">
            <Logo />
            <span className="hidden truncate text-sm text-muted sm:inline">{me.workspace}</span>
          </div>
          <div className="flex items-center gap-1">
            <span className="hidden text-sm text-muted sm:inline">{me.email}</span>
            <Button variant="ghost" onClick={signOut}>Sign out</Button>
          </div>
        </div>
      </header>
      <div className="mx-auto flex w-full max-w-6xl flex-1 flex-col px-4 py-8 sm:px-8">{children}</div>
    </SessionContext.Provider>
  );
}
