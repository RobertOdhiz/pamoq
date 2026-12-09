"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, reportBrowserIssue, ApiError, setActiveWorkspace, type Me } from "@/lib/api";
import { Plus, Search } from "lucide-react";
import { CommandPalette, openPalette } from "@/components/command-palette";
import { AccountMenu } from "@/components/account-menu";
import { WorkspaceSwitcher } from "@/components/workspace-switcher";
import { WorkspaceNavigation } from "@/components/workspace-navigation";
import { Alert, ButtonLink, Logo, Spinner } from "@/components/ui";
import { useActivity, type ActivityArea, type ActivityState } from "@/lib/activity";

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
  const activity = useActivity();
  const workspaceId = me?.workspace_id;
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
    if (!workspaceId) return;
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
  }, [workspaceId]);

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
        <div className="mx-auto flex min-h-16 w-full max-w-6xl items-center justify-between gap-3 px-4 py-2 sm:gap-6 sm:px-8">
          <div className="flex min-w-0 flex-1 items-center gap-2.5 sm:gap-4">
            <Logo />
            <span className="hidden h-6 w-px shrink-0 bg-line sm:block" aria-hidden />
            <WorkspaceSwitcher active={{ id: me.workspace_id, name: me.workspace, role: me.workspace_role }}
              workspaces={me.workspaces} switching={switching} onSwitch={(id) => void switchWorkspace(id)} />
          </div>

          <div className="flex shrink-0 items-center gap-2 sm:gap-3">
            <button type="button" onClick={openPalette} aria-label="Search" aria-keyshortcuts="Control+K Meta+K"
              className="flex size-9 items-center justify-center gap-2 rounded-lg border border-line text-sm font-medium text-muted transition hover:bg-background hover:text-foreground sm:w-auto sm:px-3">
              <Search className="size-4 shrink-0" aria-hidden />
              <span className="hidden sm:inline">Search</span>
            </button>
            <ButtonLink href="/app/new" aria-label="Add data" aria-current={pathname === "/app/new" ? "page" : undefined}
              className="size-9 px-0 py-0 sm:w-auto sm:px-3">
              <Plus className="size-4 shrink-0" aria-hidden />
              <span className="hidden whitespace-nowrap sm:inline">Add data</span>
            </ButtonLink>
            <AccountMenu me={me} />
          </div>
        </div>
        <WorkspaceNavigation pathname={pathname} states={states} invitations={me.pending_invitations} />
      </header>
      <main id="main" tabIndex={-1} className="mx-auto flex w-full min-w-0 max-w-6xl flex-1 flex-col px-4 py-8 outline-none sm:px-8">
        {error && <Alert>{error}</Alert>}
        {switching ? <Spinner className="mx-auto" /> : children}
      </main>
      <CommandPalette />
    </SessionContext.Provider>
  );
}
