"use client";

import Link from "next/link";
import { Columns2, Database, Ellipsis, LayoutDashboard, Plug, Users, X, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ActivityArea, ActivityState } from "@/lib/activity";
import { DASHBOARDS_PATH } from "@/lib/dashboards";

type Destination = {
  href: string;
  label: string;
  icon: LucideIcon;
  active: boolean;
  activity?: ActivityState;
  invitations?: number;
};

const destinationStyle = "relative flex min-h-13 w-full flex-col items-center justify-center gap-1 rounded-t-lg px-1 py-2 text-xs font-medium whitespace-nowrap transition md:min-h-12 md:flex-row md:gap-2 md:px-3 md:text-sm";
const activeStyle = "bg-accent/5 text-accent after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:rounded-t-full after:bg-accent";
const inactiveStyle = "text-muted hover:bg-background hover:text-foreground";
const activityStyle: Record<ActivityState, string> = {
  error: "bg-bad",
  running: "animate-pulse bg-warn",
  success: "bg-ok",
};
const activityLabel: Record<ActivityState, string> = {
  error: "Needs attention",
  running: "In progress",
  success: "Completed",
};

function DestinationContent({ destination }: { destination: Destination }) {
  const { icon: Icon, label, activity, invitations } = destination;
  return (
    <>
      <span className="relative shrink-0">
        <Icon className="size-4" aria-hidden />
        {activity && (
          <span title={activityLabel[activity]} className={`absolute -top-1 -right-1 grid size-2 place-items-center rounded-full ring-2 ring-surface ${activityStyle[activity]}`}>
            {activity === "error" && <X className="size-1.5 text-white" aria-hidden />}
            <span className="sr-only">{activityLabel[activity]}</span>
          </span>
        )}
      </span>
      {label}
      {!!invitations && (
        <span className="rounded-full bg-accent/10 px-1.5 text-xs tabular-nums text-accent" aria-label={`${invitations} pending invitations`}>
          {invitations > 99 ? "99+" : invitations}
        </span>
      )}
    </>
  );
}

export function WorkspaceNavigation({ pathname, states, invitations }: {
  pathname: string; states: Partial<Record<ActivityArea, ActivityState>>; invitations: number;
}) {
  const [expanded, setExpanded] = useState(false);
  const more = useRef<HTMLLIElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const primary: Destination[] = [
    { href: DASHBOARDS_PATH, label: "Dashboards", icon: LayoutDashboard, active: pathname.startsWith(DASHBOARDS_PATH) },
    { href: "/app", label: "Your data", icon: Database, active: pathname === "/app" || pathname.startsWith("/app/datasets"), activity: states.data },
    { href: "/app/compare", label: "Compare", icon: Columns2, active: pathname.startsWith("/app/compare"), activity: states.compare },
  ];
  const management: Destination[] = [
    { href: "/app/connections", label: "Connections", icon: Plug, active: pathname.startsWith("/app/connections"), activity: states.connections },
    { href: "/app/team", label: "Team", icon: Users, active: pathname === "/app/team", activity: states.team, invitations },
  ];
  const managementActivity = (["error", "running", "success"] as const).find((state) =>
    management.some((destination) => destination.activity === state));

  useEffect(() => {
    if (!expanded) return;
    function closeOutside(event: PointerEvent | FocusEvent) {
      if (event.target instanceof Node && !more.current?.contains(event.target)) setExpanded(false);
    }
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("focusin", closeOutside);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("focusin", closeOutside);
    };
  }, [expanded]);

  return (
    <nav aria-label="Workspace navigation" className="border-t border-line/70">
      <ul className="mx-auto grid max-w-3xl grid-cols-4 gap-1 px-3 pt-1 sm:gap-2 sm:px-6 md:grid-cols-5">
        {[...primary, ...management].map((destination, index) => (
          <li key={destination.href} className={index < primary.length ? undefined : "hidden md:block"}>
            <Link href={destination.href} aria-current={destination.active ? "page" : undefined}
              className={`${destinationStyle} ${destination.active ? activeStyle : inactiveStyle}`}>
              <DestinationContent destination={destination} />
            </Link>
          </li>
        ))}
        <li ref={more} className="relative md:hidden"
          onKeyDown={(event) => {
            if (event.key === "Escape" && expanded) {
              event.stopPropagation();
              setExpanded(false);
              trigger.current?.focus();
            }
          }}>
          <button ref={trigger} type="button" aria-expanded={expanded} aria-controls="workspace-more-links"
            className={`${destinationStyle} ${management.some((destination) => destination.active) ? activeStyle : inactiveStyle}`}
            onClick={() => setExpanded((open) => !open)}>
            <span className="relative">
              <Ellipsis className="size-4" aria-hidden />
              {!expanded && (invitations > 0 || managementActivity) && (
                <span className={`absolute -top-0.5 -right-1 size-1.5 rounded-full ${managementActivity ? activityStyle[managementActivity] : "bg-accent"}`} aria-hidden />
              )}
            </span>
            More<span className="sr-only"> workspace links</span>
            {!expanded && invitations > 0 && <span className="sr-only">, {invitations} pending invitations</span>}
            {!expanded && managementActivity && <span className="sr-only">, {activityLabel[managementActivity]}</span>}
          </button>
          <ul id="workspace-more-links" hidden={!expanded}
            className="absolute top-full right-0 z-50 mt-2 w-48 space-y-1 rounded-xl border border-line bg-surface p-1.5 shadow-lg">
            {management.map((destination) => (
              <li key={destination.href}>
                <Link href={destination.href} aria-current={destination.active ? "page" : undefined}
                  onClick={() => setExpanded(false)}
                  className={`flex min-h-10 items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium ${destination.active ? "bg-accent/10 text-accent" : inactiveStyle}`}>
                  <DestinationContent destination={destination} />
                </Link>
              </li>
            ))}
          </ul>
        </li>
      </ul>
    </nav>
  );
}
