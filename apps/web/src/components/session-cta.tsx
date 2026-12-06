"use client";

import { ArrowRight } from "lucide-react";
import { AccountMenu } from "@/components/account-menu";
import { ButtonLink, Skeleton } from "@/components/ui";
import { useOptionalMe } from "@/lib/use-session";

// Public pages check for a session in the browser (the pages themselves stay static and cacheable).

export function SiteHeaderActions() {
  const me = useOptionalMe();
  if (me === undefined) return <Skeleton className="h-9 w-40 rounded-lg" />;
  if (me) return (
    <div className="flex items-center gap-2">
      <ButtonLink href="/app">Open workspace</ButtonLink>
      <AccountMenu me={me} inApp={false} />
    </div>
  );
  return (
    <div className="flex items-center gap-1 sm:gap-2">
      <ButtonLink href="/login" variant="ghost">Sign in</ButtonLink>
      <ButtonLink href="/signup">Get started</ButtonLink>
    </div>
  );
}


export function DemoDataButton() {
  const me = useOptionalMe();
  return (
    <ButtonLink href={me ? "/app/new" : { pathname: "/signup", query: { next: "/app/new" } }}>
      Try it with your data <ArrowRight className="size-4" aria-hidden />
    </ButtonLink>
  );
}
