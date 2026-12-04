import Link from "next/link";
import type { ReactNode } from "react";
import { Logo } from "@/components/ui";

// Sign-in and sign-up: just the form, centred, with the essentials around it.
export function AuthShell({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-1 flex-col px-4 py-6 sm:px-10">
      <Logo />
      <main id="main" tabIndex={-1} className="mx-auto flex outline-none w-full max-w-md flex-1 flex-col justify-center py-10">{children}</main>
      <footer className="flex flex-wrap justify-center gap-x-4 gap-y-1 text-xs text-muted">
        <Link href="/privacy" className="hover:text-foreground">Privacy</Link>
        <Link href="/terms" className="hover:text-foreground">Terms</Link>
        <Link href="/cookies" className="hover:text-foreground">Cookies</Link>
      </footer>
    </div>
  );
}
