"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, type Me } from "@/lib/api";
import { Plus, Search } from "lucide-react";
import { CommandPalette, openPalette } from "@/components/command-palette";
import { AccountMenu } from "@/components/account-menu";
import { ButtonLink, Logo, Spinner } from "@/components/ui";

const SessionContext = createContext<{ me: Me; setMe: (m: Me) => void } | null>(null);

export function useMe(): Me {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useMe must be used inside <SessionShell>");
  return ctx.me;
}

// Lets a page (e.g. the profile form) update the name shown in the header right away
export function useSetMe(): (m: Me) => void {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSetMe must be used inside <SessionShell>");
  return ctx.setMe;
}

// Wraps every signed-in page: loads the user, redirects to /login if not signed in.
export function SessionShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Me>("/auth/me")
      .then(setMe)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) {
          router.replace(`/login?next=${encodeURIComponent(window.location.pathname + window.location.hash)}`);
        }
        else setError(e.message);
      });
  }, [router]);

  if (!me) {
    return (
      <div className="flex flex-1 items-center justify-center gap-3 text-muted">
        {error ?? (<><Spinner /> Loading your workspace…</>)}
      </div>
    );
  }

  return (
    <SessionContext.Provider value={{ me, setMe }}>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-3 sm:px-8">
          <div className="flex min-w-0 items-center gap-4 sm:gap-6">
            <Logo />
            <nav className="flex items-center gap-1 text-sm" aria-label="Main">
              {[
                { href: "/app", label: "Your data", active: pathname === "/app" || pathname.startsWith("/app/datasets") || pathname === "/app/new" },
                { href: "/app/connections", label: "Connections", active: pathname.startsWith("/app/connections") },
                { href: "/app/compare", label: "Compare", active: pathname.startsWith("/app/compare") },
              ].map((l) => (
                <Link key={l.href} href={l.href} aria-current={l.active ? "page" : undefined}
                  className={`rounded-md px-2.5 py-1.5 ${l.active ? "bg-background font-medium" : "text-muted hover:text-foreground"}`}>
                  {l.label}
                </Link>
              ))}
            </nav>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" onClick={openPalette} aria-keyshortcuts="Control+K Meta+K"
              className="flex items-center gap-2 rounded-lg border border-line px-3 py-2 text-sm text-muted hover:text-foreground">
              <Search className="h-4 w-4" aria-hidden />
              <span className="hidden md:inline">Search</span>
              <kbd className="hidden rounded border border-line px-1 text-[11px] md:inline">⌘K</kbd>
              <span className="sr-only md:hidden">Search</span>
            </button>
            <ButtonLink href="/app/new"><Plus className="h-4 w-4" aria-hidden /> Add data</ButtonLink>
            <AccountMenu me={me} />
          </div>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="mx-auto flex w-full max-w-6xl flex-1 flex-col px-4 py-8 outline-none sm:px-8">{children}</main>
      <CommandPalette />
    </SessionContext.Provider>
  );
}
