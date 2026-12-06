import { COOKIE_PREFS } from "@/lib/legal";

export const ONBOARDING_EVENTS = ["visit", "demo_opened", "demo_answer", "data_added", "workspace_answer", "answer_pinned"] as const;
type EventName = typeof ONBOARDING_EVENTS[number];

export const CONSENT_CHANGED = "pamoq:consent-changed";
const KEY = "pamoq:onboarding";
const MAX_SESSION_MS = 24 * 60 * 60 * 1000;

type Visit = { started: number; events: EventName[] };

export function analyticsAllowed(cookies: string) {
  const value = cookies.split(";").map((part) => part.trim()).find((part) => part.startsWith(`${COOKIE_PREFS}=`));
  try {
    return !!value && JSON.parse(decodeURIComponent(value.slice(COOKIE_PREFS.length + 1))).analytics === true;
  } catch {
    return false;
  }
}

export function resetOnboarding() {
  try { sessionStorage.removeItem(KEY); } catch { /* storage may be blocked */ }
}

export function trackOnboarding(event: EventName) {
  if (!analyticsAllowed(document.cookie)) return;

  const now = Date.now();
  try {
    const stored = JSON.parse(sessionStorage.getItem(KEY) ?? "null") as Visit | null;
    const active = stored && now >= stored.started && now - stored.started < MAX_SESSION_MS ? stored : null;
    if (!active && event !== "visit" && event !== "demo_opened") return;
    const visit = active ?? { started: now, events: [] };
    for (const name of ["visit", event] as const) {
      if (visit.events.includes(name)) continue;
      visit.events.push(name);
      void fetch("/api/onboarding-event", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          event: name,
          seconds: Math.floor((now - visit.started) / 1000),
          afterDemo: visit.events.includes("demo_opened"),
        }),
        keepalive: true,
      }).catch(() => {});
    }
    sessionStorage.setItem(KEY, JSON.stringify(visit));
  } catch {
    // Onboarding remains usable when the browser blocks storage or event delivery.
  }
}
