"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui";
import { reportBrowserIssue } from "@/lib/api";

export default function WorkspaceError({ error, retry }: { error: Error; retry: () => void }) {
  const [reference, setReference] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    reportBrowserIssue("browser_error").then((ref) => { if (active) setReference(ref); });
    return () => { active = false; };
  }, [error]);

  return (
    <section role="alert" className="flex flex-col items-start gap-3 rounded-xl border border-line bg-surface p-5">
      <h1 className="text-lg font-semibold">This page couldn&apos;t load</h1>
      {reference && <p className="break-all text-sm text-muted">Reference <code>{reference}</code></p>}
      <Button onClick={retry}>Try again</Button>
    </section>
  );
}
