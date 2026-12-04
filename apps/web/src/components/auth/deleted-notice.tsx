"use client";

import { CheckCircle2, X } from "lucide-react";
import { useEffect, useState } from "react";

// Confirms an account deletion after the redirect to sign-in (?deleted=1), then tidies the URL
export function DeletedNotice() {
  const [show, setShow] = useState(false);
  useEffect(() => {
    const url = new URL(window.location.href);
    if (url.searchParams.get("deleted") !== "1") return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- reads the URL after mount
    setShow(true);
    url.searchParams.delete("deleted");
    window.history.replaceState(null, "", url.pathname + url.search + url.hash);
  }, []);
  if (!show) return null;
  return (
    <div role="status" className="fixed inset-x-4 top-20 z-50 mx-auto flex max-w-md items-center gap-3 rounded-xl border border-line bg-surface p-4 shadow-lg">
      <CheckCircle2 className="h-5 w-5 shrink-0 text-ok" />
      <p className="flex-1 text-sm">Your account and all its data have been deleted.</p>
      <button type="button" aria-label="Dismiss" onClick={() => setShow(false)} className="text-muted hover:text-foreground"><X className="h-4 w-4" /></button>
    </div>
  );
}
