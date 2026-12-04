"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { BookOpen, Database, LayoutGrid, LogOut, Plug, Settings, ShieldCheck, User } from "lucide-react";
import { useEffect, useId, useRef, useState, type ComponentType } from "react";
import { api, type Me } from "@/lib/api";
import { forgetSession } from "@/lib/use-session";

export function initials(name: string, email: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  return (parts[0]?.slice(0, 2) || email.slice(0, 2)).toUpperCase();
}

export function Avatar({ me, className = "h-8 w-8 text-xs" }: { me: Me; className?: string }) {
  return (
    <span aria-hidden className={`flex shrink-0 select-none items-center justify-center rounded-full bg-accent font-semibold text-white ${className}`}>
      {initials(me.name, me.email)}
    </span>
  );
}

type Item = { href: string; label: string; icon: ComponentType<{ className?: string }> };

// The signed-in user's avatar; their details and account shortcuts live in its menu, not the nav.
// Keyboard: Enter/Space/↓ opens, ↑/↓/Home/End move, Esc closes and returns focus, Tab leaves.
export function AccountMenu({ me, inApp = true }: { me: Me; inApp?: boolean }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const id = useId();

  const groups: Item[][] = [
    inApp ? [] : [{ href: "/app", label: "Open your workspace", icon: LayoutGrid }],
    [
      { href: "/app/settings#profile", label: "Your profile", icon: User },
    ],
    [
      { href: "/app", label: "Your data", icon: Database },
      { href: "/app/connections", label: "Connections", icon: Plug },
      { href: "/app/settings", label: "Workspace settings", icon: Settings },
      { href: "/app/settings#privacy", label: "Privacy & data", icon: ShieldCheck },
    ],
    [{ href: "/docs", label: "Help and guides", icon: BookOpen }],
  ].filter((g) => g.length);

  const items = () => [...(menu.current?.querySelectorAll<HTMLElement>("[role=menuitem]") ?? [])];

  useEffect(() => {
    if (!open) return;
    items()[0]?.focus();
    const onDown = (e: PointerEvent) => {
      if (!menu.current?.contains(e.target as Node) && !button.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [open]);

  function close(focus = true) {
    setOpen(false);
    if (focus) button.current?.focus();
  }

  function onKey(e: React.KeyboardEvent) {
    const list = items();
    const i = list.indexOf(document.activeElement as HTMLElement);
    const go = (n: number) => { e.preventDefault(); list[(n + list.length) % list.length]?.focus(); };
    if (e.key === "ArrowDown") go(i + 1);
    else if (e.key === "ArrowUp") go(i - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(list.length - 1);
    else if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "Tab") close(false);
  }

  async function signOut() {
    await api("/auth/logout", { method: "POST" }).catch(() => {});
    forgetSession();
    router.replace(inApp ? "/login" : "/");
    if (!inApp) router.refresh();
  }

  const itemClass = "flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm outline-none hover:bg-background focus-visible:bg-background focus-visible:ring-2 focus-visible:ring-accent";

  return (
    <div className="relative">
      <button ref={button} type="button" aria-haspopup="menu" aria-expanded={open} aria-controls={id}
        aria-label={`Account menu for ${me.name}`}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={(e) => { if (e.key === "ArrowDown" && !open) { e.preventDefault(); setOpen(true); } }}
        className="rounded-full p-0.5 outline-none ring-offset-2 ring-offset-surface hover:ring-2 hover:ring-line focus-visible:ring-2 focus-visible:ring-accent">
        <Avatar me={me} />
      </button>
      {open && (
        <div ref={menu} id={id} role="menu" aria-label="Account" onKeyDown={onKey}
          className="absolute right-0 top-full z-50 mt-2 w-64 rounded-xl border border-line bg-surface p-1.5 shadow-lg">
          <div className="flex items-center gap-3 px-2.5 pb-2.5 pt-1.5">
            <Avatar me={me} className="h-9 w-9 text-sm" />
            <div className="min-w-0">
              <p className="truncate text-sm font-medium">{me.name}</p>
              <p className="truncate text-xs text-muted">{me.email}</p>
              <p className="truncate text-xs text-muted">{me.workspace}</p>
            </div>
          </div>
          {groups.map((g, gi) => (
            <div key={gi} role="group" className="border-t border-line py-1">
              {g.map((it) => (
                <Link key={it.label} href={it.href} role="menuitem" tabIndex={-1} onClick={() => close(false)} className={itemClass}>
                  <it.icon className="h-4 w-4 text-muted" aria-hidden /> {it.label}
                </Link>
              ))}
            </div>
          ))}
          <div role="group" className="border-t border-line pt-1">
            <button type="button" role="menuitem" tabIndex={-1} onClick={signOut} className={itemClass}>
              <LogOut className="h-4 w-4 text-muted" aria-hidden /> Sign out
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
