"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, reportBrowserIssue, ApiError, setActiveWorkspace, type Me } from "@/lib/api";
import { Columns2, Database, LayoutDashboard, Menu, Plug, Plus, Search, Users, X } from "lucide-react";
import { CommandPalette, openPalette } from "@/components/command-palette";
import { AccountMenu } from "@/components/account-menu";
import { WorkspaceSwitcher } from "@/components/workspace-switcher";
import { Alert, ButtonLink, Logo, Spinner } from "@/components/ui";
import { useActivity, type ActivityArea, type ActivityState } from "@/lib/activity";
import { DASHBOARDS_PATH } from "@/lib/dashboards";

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
  const activity = useActivity();
  const [background, setBackground] = useState<{ data?: ActivityState; connections?: ActivityState }>({});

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

  useEffect(() => {
    if (!me) return;
    let active = true;
    const refresh = async () => {
      const [connections, datasets, session] = await Promise.allSettled([
        api<{ status: string; datasets: { status: string }[] }[]>("/connections"),
        api<{ status: string; improving: boolean }[]>("/datasets"),
        api<Me>("/auth/me"),
      ]);
      if (!active) return;
      const connectionRows = connections.status === "fulfilled" ? connections.value : [];
      const dataRows = datasets.status === "fulfilled" ? datasets.value : [];
      setBackground({
        connections: connectionRows.some((c) => c.status === "error") ? "error" : connectionRows.some((c) => ["new", "queued", "syncing"].includes(c.status)) ? "running" : undefined,
        data: dataRows.some((d) => d.status === "error") ? "error" : dataRows.some((d) => !["ready", "error"].includes(d.status) || d.improving) || connectionRows.some((c) => c.datasets.some((d) => !["ready", "error"].includes(d.status))) ? "running" : undefined,
      });
      if (session.status === "fulfilled") setMe((current) => current?.workspace_id === session.value.workspace_id ? { ...current, pending_invitations: session.value.pending_invitations } : current);
    };
    void refresh();
    const timer = setInterval(() => { if (!document.hidden) void refresh(); }, 12000);
    return () => { active = false; clearInterval(timer); };
  }, [me?.workspace_id]);

  const states: Partial<Record<ActivityArea, ActivityState>> = {
    data: activity.data === "running" ? "running" : background.data ?? activity.data,
    connections: activity.connections === "running" ? "running" : background.connections ?? activity.connections,
    compare: activity.compare,
    team: activity.team,
  };
  const tabState = Object.values(states).includes("error") ? "error" : Object.values(states).includes("running") ? "running" : Object.values(states).includes("success") ? "success" : undefined;

  useEffect(() => {
    if (!me || !tabState) return;
    const icon = document.createElement("link");
    icon.rel = "icon";
    const color = { error: "#e34e5c", running: "#f59e0b", success: "#22a76b" }[tabState];
    icon.href = `data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="112" fill="#221944"/><circle cx="236" cy="228" r="92" fill="none" stroke="white" stroke-width="58"/><rect x="115" y="136" width="58" height="268" rx="29" fill="white"/><circle cx="384" cy="376" r="40" fill="#b8a5ff"/><circle cx="423" cy="423" r="75" fill="white"/><circle cx="423" cy="423" r="57" fill="${color}"/>${tabState === "error" ? '<path d="M403 403l40 40m0-40l-40 40" stroke="white" stroke-width="13" stroke-linecap="round"/>' : ""}</svg>`)}`;
    document.head.appendChild(icon);
    return () => { icon.remove(); };
  }, [me, tabState]);

  if (!me) {
    return (
      <div className="flex flex-1 items-center justify-center gap-3 text-muted">
        {error ?? (<><Spinner /> Loading your workspace…</>)}
      </div>
    );
  }

  const links = [
    { href: "/app", label: "Your data", icon: Database, area: "data" as const, active: pathname === "/app" || pathname.startsWith("/app/datasets") || pathname === "/app/new" },
    { href: "/app/connections", label: "Connections", icon: Plug, area: "connections" as const, active: pathname.startsWith("/app/connections") },
    { href: "/app/compare", label: "Compare", icon: Columns2, area: "compare" as const, active: pathname.startsWith("/app/compare") },
    { href: "/app/team", label: "Team", icon: Users, area: "team" as const, active: pathname === "/app/team" },
  ];
  const dashboardsActive = pathname.startsWith(DASHBOARDS_PATH);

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
            <Link href={DASHBOARDS_PATH} aria-current={dashboardsActive ? "page" : undefined}
              className={`hidden min-h-8 items-center whitespace-nowrap rounded-lg px-2.5 py-1.5 text-sm font-medium transition lg:flex ${dashboardsActive
                ? "bg-surface text-foreground shadow-sm ring-1 ring-line"
                : "text-muted hover:bg-surface hover:text-foreground"}`}>Dashboards</Link>
            {links.map(({ href, label, active, icon: Icon, area }) => (
              <Link key={href} href={href} aria-current={active ? "page" : undefined}
                onClick={() => setOpenNavigation(false)}
                className={`flex min-h-9 items-center gap-2 whitespace-nowrap rounded-lg px-2.5 py-2 text-sm font-medium transition lg:min-h-8 lg:py-1.5 ${active
                  ? "bg-accent/10 text-accent lg:bg-surface lg:text-foreground lg:shadow-sm lg:ring-1 lg:ring-line"
                  : "text-muted hover:bg-background hover:text-foreground lg:hover:bg-surface"}`}>
                <Icon className="size-4 shrink-0 lg:hidden" aria-hidden />
                {label}
                {states[area] && <span title={`${label}: ${states[area]}`} aria-label={`${label}: ${states[area]}`} className={`inline-flex shrink-0 items-center justify-center rounded-full ${states[area] === "error" ? "size-3.5 bg-bad text-white" : states[area] === "running" ? "size-2.5 animate-pulse bg-warn" : "size-2.5 bg-ok"}`}>{states[area] === "error" ? <X className="size-2.5" aria-hidden /> : <span className="sr-only">{states[area]}</span>}</span>}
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
            <Link href={DASHBOARDS_PATH} aria-label="Dashboards" aria-current={dashboardsActive ? "page" : undefined}
              onClick={() => setOpenNavigation(false)}
              className={`flex min-h-9 items-center justify-center gap-1.5 rounded-lg px-2 text-sm font-medium transition lg:hidden ${dashboardsActive
                ? "bg-accent/10 text-accent" : "text-muted hover:bg-background hover:text-foreground"}`}>
              <LayoutDashboard className="size-4 shrink-0" aria-hidden /> Dashboards
            </Link>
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
              {!openNavigation && tabState && !me.pending_invitations && <span className={`absolute right-1 top-1 size-1.5 rounded-full ${tabState === "error" ? "bg-bad" : tabState === "running" ? "bg-warn" : "bg-ok"}`} aria-hidden />}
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
