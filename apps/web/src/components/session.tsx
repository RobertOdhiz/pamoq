"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, setActiveWorkspace, type Me } from "@/lib/api";
import { Menu, Plus, Search } from "lucide-react";
import { CommandPalette, openPalette } from "@/components/command-palette";
import { AccountMenu } from "@/components/account-menu";
import { Alert, ButtonLink, Logo, Spinner } from "@/components/ui";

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
  const [switching, setSwitching] = useState(false);
  const [openNavigation, setOpenNavigation] = useState(false);

  useEffect(() => {
    api<Me>("/auth/me")
      .then((session) => {
        setActiveWorkspace(session.workspace_id);
        setMe(session);
      })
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

  const links = [
    { href: "/app", label: "Your data", active: pathname === "/app" || pathname.startsWith("/app/datasets") || pathname === "/app/new" },
    { href: "/app/connections", label: "Connections", active: pathname.startsWith("/app/connections") },
    { href: "/app/compare", label: "Compare", active: pathname.startsWith("/app/compare") },
    { href: "/app/team", label: "Team", active: pathname === "/app/team" },
  ];

  async function switchWorkspace(id: string) {
    if (id === me?.workspace_id || switching) return;
    setSwitching(true);
    setError(null);
    try {
      await api("/workspace/active", { method: "PUT", body: JSON.stringify({ workspace_id: id }) });
      window.location.assign(new URL("/app", window.location.origin));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not switch workspaces.");
      setSwitching(false);
    }
  }

  return (
    <SessionContext.Provider value={{ me, setMe }}>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex w-full max-w-6xl items-center gap-2 px-3 py-3 sm:gap-4 sm:px-8">
          <Logo />
          <label className="min-w-0 flex-1 md:max-w-56">
            <span className="sr-only">Active workspace</span>
            <select value={me.workspace_id} onChange={(e) => void switchWorkspace(e.target.value)}
              disabled={switching} title={me.workspace}
              className="w-full truncate rounded-lg border border-line bg-background px-2 py-2 text-sm font-medium">
              {me.workspaces.map((workspace) => (
                <option key={workspace.id} value={workspace.id}>{workspace.name}</option>
              ))}
            </select>
          </label>
          <button type="button" className="rounded-lg p-2 hover:bg-background md:hidden"
            aria-label={me.pending_invitations ? `Navigation, ${me.pending_invitations} pending invitations` : "Navigation"} aria-controls="workspace-navigation" aria-expanded={openNavigation}
            onClick={() => setOpenNavigation(!openNavigation)}>
            <Menu className="h-5 w-5" aria-hidden />
          </button>
          <nav aria-label="Main" className="hidden flex-1 items-center gap-1 text-sm md:flex">
            {links.map((link) => (
              <Link key={link.href} href={link.href} aria-current={link.active ? "page" : undefined}
                className={`whitespace-nowrap rounded-md px-2.5 py-2 ${link.active ? "bg-background font-medium" : "text-muted hover:text-foreground"}`}>
                {link.label}{link.href === "/app/team" && me.pending_invitations > 0 && (
                  <span className="ml-1 rounded-full bg-accent/10 px-1.5 text-xs text-accent">{me.pending_invitations}</span>
                )}
              </Link>
            ))}
          </nav>
          <button type="button" onClick={openPalette} aria-label="Search" aria-keyshortcuts="Control+K Meta+K"
            className="hidden shrink-0 rounded-lg border border-line p-2 text-muted hover:text-foreground md:block">
            <Search className="h-4 w-4" aria-hidden />
          </button>
          <ButtonLink href="/app/new" className="hidden shrink-0 lg:inline-flex">
            <Plus className="h-4 w-4" aria-hidden /> Add data
          </ButtonLink>
          <AccountMenu me={me} />
        </div>
        <nav id="workspace-navigation" aria-label="Mobile navigation" hidden={!openNavigation}
          className="space-y-1 border-t border-line px-3 py-2 text-sm md:hidden">
          {links.map((link) => (
            <Link key={link.href} href={link.href} onClick={() => setOpenNavigation(false)}
              aria-current={link.active ? "page" : undefined}
              className={`block rounded-lg px-3 py-2.5 ${link.active ? "bg-background font-medium" : "text-muted"}`}>
              {link.label}{link.href === "/app/team" && me.pending_invitations > 0 ? ` (${me.pending_invitations})` : ""}
            </Link>
          ))}
          <Link className="block rounded-lg px-3 py-2.5" href="/app/new" onClick={() => setOpenNavigation(false)}>Add data</Link>
          <button type="button" className="w-full rounded-lg px-3 py-2.5 text-left" onClick={() => {
            setOpenNavigation(false);
            openPalette();
          }}>Search</button>
        </nav>
      </header>
      <main id="main" tabIndex={-1} className="mx-auto flex w-full min-w-0 max-w-6xl flex-1 flex-col px-4 py-8 outline-none sm:px-8">
        {error && <Alert>{error}</Alert>}
        {switching ? <Spinner className="mx-auto" /> : children}
      </main>
      <CommandPalette />
    </SessionContext.Provider>
  );
}
