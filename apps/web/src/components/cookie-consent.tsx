"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { CONSENT_CHANGED, resetOnboarding } from "@/lib/onboarding";
import { COOKIE_PREFS } from "@/lib/legal";

type Prefs = { essential: true; analytics: boolean; decided: string };
const OPEN_EVENT = "pamoq:cookie-settings";

function readPrefs(): Prefs | null {
  const raw = document.cookie.split("; ").find((c) => c.startsWith(`${COOKIE_PREFS}=`));
  if (!raw) return null;
  try { return JSON.parse(decodeURIComponent(raw.split("=").slice(1).join("="))); } catch { return null; }
}

function savePrefs(analytics: boolean) {
  const prefs: Prefs = { essential: true, analytics, decided: new Date().toISOString() };
  const secure = location.protocol === "https:" ? "; Secure" : "";
  // Essential cookie: it remembers this choice for 6 months
  document.cookie = `${COOKIE_PREFS}=${encodeURIComponent(JSON.stringify(prefs))}; Max-Age=${60 * 60 * 24 * 182}; Path=/; SameSite=Lax${secure}`;
}

export function openCookieSettings() {
  window.dispatchEvent(new Event(OPEN_EVENT));
}

export function CookieSettingsButton({ className = "" }: { className?: string }) {
  return <button type="button" onClick={openCookieSettings} className={className}>Cookie settings</button>;
}

// Banner on first visit + a settings dialog reachable from every footer.
export function CookieConsent() {
  const [banner, setBanner] = useState(false);
  const [analytics, setAnalytics] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const prefs = readPrefs();
    // Reading a browser-only value after mount; the server can't know it
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (!prefs) setBanner(true);
    else setAnalytics(prefs.analytics);
    const open = () => { setAnalytics(readPrefs()?.analytics ?? false); dialog.current?.showModal(); };
    window.addEventListener(OPEN_EVENT, open);
    return () => window.removeEventListener(OPEN_EVENT, open);
  }, []);

  function decide(allowAnalytics: boolean) {
    savePrefs(allowAnalytics);
    if (!allowAnalytics) resetOnboarding();
    window.dispatchEvent(new Event(CONSENT_CHANGED));
    setAnalytics(allowAnalytics);
    setBanner(false);
    dialog.current?.close();
  }

  return (
    <>
      {banner && (
        <div role="region" aria-label="Cookie notice"
          className="fixed inset-x-0 bottom-0 z-50 border-t border-line bg-surface/95 px-4 py-4 shadow-[0_-8px_30px_rgba(0,0,0,0.12)] backdrop-blur sm:px-8">
          <div className="mx-auto flex max-w-5xl flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-muted">
              pamoq uses <strong className="text-foreground">essential cookies</strong> to keep you signed in and
              remember this choice. You can enable product analytics in Settings.{" "}
              <Link href="/cookies" className="font-medium text-accent hover:underline">Cookie policy</Link>
            </p>
            <div className="flex shrink-0 gap-2">
              <button type="button" onClick={() => dialog.current?.showModal()}
                className="rounded-lg border border-line px-4 py-2 text-sm font-medium hover:bg-background">Settings</button>
              <button type="button" onClick={() => decide(false)}
                className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:opacity-90">OK</button>
            </div>
          </div>
        </div>
      )}

      <dialog ref={dialog} aria-labelledby="cookie-title"
        className="m-auto w-[min(32rem,calc(100vw-2rem))] rounded-2xl border border-line bg-surface p-0 text-foreground backdrop:bg-black/50">
        <div className="flex flex-col gap-5 p-6">
          <div className="flex flex-col gap-1">
            <h2 id="cookie-title" className="text-lg font-semibold">Cookie settings</h2>
            <p className="text-sm text-muted">Choose what pamoq may store in your browser. You can change this any time from the footer.</p>
          </div>
          <div className="flex items-start justify-between gap-4 rounded-xl border border-line p-4">
            <div className="flex flex-col gap-1">
              <span className="font-medium">Essential</span>
              <span className="text-sm text-muted">Keep you signed in (<code className="text-xs">pamoq_session</code>) and remember this choice. pamoq can&apos;t work without them.</span>
            </div>
            <span className="shrink-0 rounded-full bg-ok/10 px-2.5 py-0.5 text-xs font-medium text-ok">Always on</span>
          </div>
          <label className="flex cursor-pointer items-start justify-between gap-4 rounded-xl border border-line p-4">
            <span className="flex flex-col gap-1">
              <span className="font-medium">Product analytics</span>
              <span className="text-sm text-muted">Measure how people reach a first answer or add their own data. This uses temporary session storage and stays off unless you turn it on.</span>
            </span>
            <input type="checkbox" role="switch" checked={analytics} onChange={(e) => setAnalytics(e.target.checked)}
              className="mt-1 h-5 w-5 shrink-0 accent-[var(--accent)]" />
          </label>
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" onClick={() => decide(false)} className="rounded-lg border border-line px-4 py-2 text-sm font-medium hover:bg-background">Essential only</button>
            <button type="button" onClick={() => decide(analytics)} className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:opacity-90">Save choices</button>
          </div>
        </div>
      </dialog>
    </>
  );
}
