"use client";

import { useEffect, useState } from "react";

type Service = { ok: boolean; state: "ok" | "starting" | "down" | "error"; detail: string };
type Health = { status: "ok" | "degraded" | "unreachable"; services: Record<string, Service> };

const SERVICES: { key: string; label: string; what: string }[] = [
  { key: "app_db", label: "App database", what: "Accounts and settings" },
  { key: "warehouse", label: "Data warehouse", what: "Where your data lives" },
  { key: "metabase", label: "Analytics engine", what: "Charts and dashboards" },
  { key: "llm", label: "AI model", what: "Answers your questions" },
];

const STATE_STYLE: Record<string, { dot: string; text: string; label: string }> = {
  ok: { dot: "bg-ok", text: "text-ok", label: "Ready" },
  starting: { dot: "bg-warn animate-pulse", text: "text-warn", label: "Starting" },
  down: { dot: "bg-bad", text: "text-bad", label: "Unavailable" },
  error: { dot: "bg-bad", text: "text-bad", label: "Needs attention" },
  unknown: { dot: "bg-muted animate-pulse", text: "text-muted", label: "Checking" },
};

export function ServiceStatus() {
  const [health, setHealth] = useState<Health | null>(null);
  const [checkedAt, setCheckedAt] = useState<Date | null>(null);

  useEffect(() => {
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      let next: Health;
      try {
        const res = await fetch("/api/health", { cache: "no-store" });
        next = await res.json();
      } catch {
        next = { status: "unreachable", services: {} };
      }
      if (stop) return;
      setHealth(next);
      setCheckedAt(new Date());
      // Poll quickly while things start up, slowly once everything is ready.
      timer = setTimeout(poll, next.status === "ok" ? 15000 : 3000);
    };
    poll();
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, []);

  const allReady = health?.status === "ok";
  const apiDown = health?.status === "unreachable";

  return (
    <section aria-live="polite" className="w-full">
      <div className="mb-6 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold">
          {!health
            ? "Checking services…"
            : allReady
              ? "Everything is ready"
              : apiDown
                ? "Can't reach the pamoq API"
                : "Getting things ready"}
        </h2>
        {checkedAt && (
          <span className="text-sm text-muted">Checked {checkedAt.toLocaleTimeString()}</span>
        )}
      </div>

      <ul className="grid gap-3 sm:grid-cols-2">
        {SERVICES.map(({ key, label, what }) => {
          const svc = health?.services[key];
          const style = STATE_STYLE[svc?.state ?? (apiDown ? "down" : "unknown")];
          return (
            <li key={key} className="rounded-xl border border-line bg-surface p-4">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="font-medium">{label}</p>
                  <p className="text-sm text-muted">{what}</p>
                </div>
                <span className={`flex shrink-0 items-center gap-2 text-sm font-medium ${style.text}`}>
                  <span className={`h-2.5 w-2.5 rounded-full ${style.dot}`} />
                  {style.label}
                </span>
              </div>
              {svc && !svc.ok && (
                <p className="mt-3 break-words text-sm text-muted">{svc.detail}</p>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
