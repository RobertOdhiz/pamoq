"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, reportBrowserIssue, ApiError, setActiveWorkspace, type Me } from "@/lib/api";
import { Columns2, Database, Menu, Plug, Plus, Search, Users, X } from "lucide-react";
import { CommandPalette, openPalette } from "@/components/command-palette";
import { AccountMenu } from "@/components/account-menu";
import { WorkspaceSwitcher } from "@/components/workspace-switcher";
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

  useEffect(() => {
    if (!me) return;
    const report = () => reportBrowserIssue("browser_error");
    window.addEventListener("error", report);
    window.addEventListener("unhandledrejection", report);
    return () => {
      window.removeEventListener("error", report);
      window.removeEventListener("unhandledrejection", report);
    };
  }, [me]);

  if (!me) {
    return (
      <div className="flex flex-1 items-center justify-center gap-3 text-muted">
        {error ?? (<><Spinner /> Loading your workspace…</>)}
      </div>
    );
  }

  const links = [
    { href: "/app", label: "Your data", icon: Database, active: pathname === "/app" || pathname.startsWith("/app/datasets") || pathname === "/app/new" },
    { href: "/app/connections", label: "Connections", icon: Plug, active: pathname.startsWith("/app/connections") },
    { href: "/app/compare", label: "Compare", icon: Columns2, active: pathname.startsWith("/app/compare") },
    { href: "/app/team", label: "Team", icon: Users, active: pathname === "/app/team" },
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
      <header className="relative z-40 border-b border-line bg-surface">
        <div className="mx-auto grid w-full max-w-6xl grid-cols-[minmax(0,1fr)_auto] items-center gap-x-2 px-3 sm:gap-x-4 sm:px-8 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
          <div className="flex min-w-0 items-center gap-2.5 py-3 sm:gap-4">
            <Logo />
            <span className="hidden h-6 w-px shrink-0 bg-line sm:block" aria-hidden />
            <WorkspaceSwitcher active={{ id: me.workspace_id, name: me.workspace, role: me.workspace_role }}
              workspaces={me.workspaces} switching={switching} onSwitch={(id) => void switchWorkspace(id)} />
          </div>

          <nav id="workspace-navigation" aria-label="Main navigation"
            className={`order-last col-span-2 grid-cols-2 gap-1 border-t border-line py-2.5 lg:order-none lg:col-span-1 lg:inline-flex lg:items-center lg:rounded-xl lg:border lg:bg-background/70 lg:p-1 ${openNavigation ? "grid" : "hidden"}`}>
            {links.map(({ href, label, active, icon: Icon }) => (
              <Link key={href} href={href} aria-current={active ? "page" : undefined}
                onClick={() => setOpenNavigation(false)}
                className={`flex min-h-9 items-center gap-2 whitespace-nowrap rounded-lg px-2.5 py-2 text-sm font-medium transition lg:min-h-8 lg:py-1.5 ${active
                  ? "bg-accent/10 text-accent lg:bg-surface lg:text-foreground lg:shadow-sm lg:ring-1 lg:ring-line"
                  : "text-muted hover:bg-background hover:text-foreground lg:hover:bg-surface"}`}>
                <Icon className="size-4 shrink-0 lg:hidden" aria-hidden />
                {label}
                {href === "/app/team" && me.pending_invitations > 0 && (
                  <span className="rounded-full bg-accent/10 px-1.5 text-xs tabular-nums text-accent"
                    aria-label={`${me.pending_invitations} pending invitations`}>
                    {me.pending_invitations}
                  </span>
                )}
              </Link>
            ))}
            <button type="button" className="flex min-h-9 items-center gap-2 rounded-lg px-2.5 py-2 text-sm font-medium text-muted hover:bg-background sm:hidden"
              onClick={() => { setOpenNavigation(false); openPalette(); }}>
              <Search className="size-4" aria-hidden /> Search
            </button>
            <Link href="/app/new" onClick={() => setOpenNavigation(false)}
              className="flex min-h-9 items-center gap-2 rounded-lg px-2.5 py-2 text-sm font-medium text-accent hover:bg-background sm:hidden">
              <Plus className="size-4" aria-hidden /> Add data
            </Link>
          </nav>

          <div className="flex shrink-0 items-center justify-self-end gap-1.5 py-3 sm:gap-2.5">
            <button type="button" onClick={openPalette} aria-label="Search" aria-keyshortcuts="Control+K Meta+K"
              className="hidden size-9 items-center justify-center rounded-lg border border-line text-muted transition hover:bg-background hover:text-foreground sm:flex">
              <Search className="size-4" aria-hidden />
            </button>
            <div className="hidden sm:block">
              <ButtonLink href="/app/new" className="h-9 whitespace-nowrap px-3">
                <Plus className="size-4" aria-hidden /> Add data
              </ButtonLink>
            </div>
            <button type="button" className="relative flex size-9 items-center justify-center rounded-lg text-muted transition hover:bg-background hover:text-foreground lg:hidden"
              aria-label={me.pending_invitations ? `Navigation, ${me.pending_invitations} pending invitations` : "Navigation"}
              aria-controls="workspace-navigation" aria-expanded={openNavigation}
              onClick={() => setOpenNavigation(!openNavigation)}>
              {openNavigation ? <X className="size-5" aria-hidden /> : <Menu className="size-5" aria-hidden />}
              {!openNavigation && me.pending_invitations > 0 && (
                <span className="absolute right-1 top-1 size-1.5 rounded-full bg-accent" aria-hidden />
              )}
            </button>
            <AccountMenu me={me} />
          </div>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="mx-auto flex w-full min-w-0 max-w-6xl flex-1 flex-col px-4 py-8 outline-none sm:px-8">
        {error && <Alert>{error}</Alert>}
        {switching ? <Spinner className="mx-auto" /> : children}
      </main>
      <CommandPalette />
    </SessionContext.Provider>
  );
}
