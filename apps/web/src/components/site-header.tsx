"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { BookOpen, Menu, ShieldCheck, Activity, X } from "lucide-react";
import { useRef, useState } from "react";
import { SiteHeaderActions } from "@/components/session-cta";
import { Logo } from "@/components/ui";

const NAV = [
  { href: "/docs", label: "Docs", icon: BookOpen },
  { href: "/privacy", label: "Privacy", icon: ShieldCheck },
  { href: "/status", label: "Status", icon: Activity },
];

export function SiteHeader() {
  const pathname = usePathname();
  const toggle = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);

  return (
    <header className="sticky top-0 z-40 border-b border-line bg-background/95 backdrop-blur"
      onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          setOpen(false);
          toggle.current?.focus();
        }
      }}>
      <div className="mx-auto grid w-full max-w-7xl grid-cols-[minmax(0,1fr)_auto] items-center gap-x-2 px-4 sm:px-8 md:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
        <Logo />
        <nav id="site-navigation" aria-label="Main navigation"
          className={`${open ? "grid" : "hidden"} order-last col-span-2 grid-cols-2 gap-1 border-t border-line py-2 md:order-none md:col-span-1 md:flex md:rounded-xl md:border md:bg-surface md:p-1`}>
          {NAV.map(({ href, label, icon: Icon }) => {
            const active = pathname === href || pathname.startsWith(`${href}/`);
            return (
              <Link key={href} href={href} aria-current={active ? pathname === href ? "page" : "location" : undefined}
                onClick={() => setOpen(false)}
                className={`flex min-h-10 items-center gap-2 rounded-lg px-3 text-sm font-medium md:min-h-8 ${active ? "bg-accent/10 text-accent" : "text-muted hover:bg-background hover:text-foreground"}`}>
                <Icon className="size-4 md:hidden" aria-hidden />{label}
              </Link>
            );
          })}
        </nav>
        <div className="flex items-center gap-1 justify-self-end py-3 sm:gap-2">
          <SiteHeaderActions />
          <button ref={toggle} type="button" aria-label="Navigation" aria-controls="site-navigation" aria-expanded={open}
            onClick={() => setOpen(!open)}
            className="grid size-9 shrink-0 place-items-center rounded-lg text-muted hover:bg-surface hover:text-foreground md:hidden">
            {open ? <X className="size-5" aria-hidden /> : <Menu className="size-5" aria-hidden />}
          </button>
        </div>
      </div>
    </header>
  );
}
