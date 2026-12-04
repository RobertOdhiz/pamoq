// Shared building blocks. Keep styling here so pages stay consistent.

import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";

const base =
  "inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-sm font-medium transition " +
  "disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";
const variants = {
  primary: "bg-accent text-white hover:opacity-90",
  secondary: "border border-line bg-surface hover:bg-background",
  ghost: "text-muted hover:text-foreground",
};

type Variant = keyof typeof variants;

export function Button({ variant = "primary", className = "", ...props }:
  ComponentProps<"button"> & { variant?: Variant }) {
  return <button className={`${base} ${variants[variant]} ${className}`} {...props} />;
}

export function ButtonLink({ variant = "primary", className = "", ...props }:
  ComponentProps<typeof Link> & { variant?: Variant }) {
  return <Link className={`${base} ${variants[variant]} ${className}`} {...props} />;
}

export function Field({ label, hint, className = "", ...props }: ComponentProps<"input"> & { label: string; hint?: string }) {
  return (
    <label className="flex flex-col gap-1.5 text-sm">
      <span className="font-medium">{label}</span>
      <input
        className={`rounded-lg border border-line bg-surface px-3 py-2.5 text-base outline-none transition focus:border-accent focus:ring-2 focus:ring-accent/20 ${className}`}
        {...props}
      />
      {hint && <span className="text-muted">{hint}</span>}
    </label>
  );
}

export function TextArea({ label, hint, ...props }: ComponentProps<"textarea"> & { label: string; hint?: string }) {
  return (
    <label className="flex flex-col gap-1.5 text-sm">
      <span className="font-medium">{label}</span>
      <textarea
        className="min-h-28 rounded-lg border border-line bg-surface px-3 py-2.5 font-mono text-sm outline-none transition focus:border-accent focus:ring-2 focus:ring-accent/20"
        {...props}
      />
      {hint && <span className="text-muted">{hint}</span>}
    </label>
  );
}

export function Alert({ children, tone = "bad" }: { children: ReactNode; tone?: "bad" | "warn" }) {
  const color = tone === "bad" ? "border-bad/30 text-bad" : "border-warn/30 text-warn";
  return <p role="alert" className={`rounded-lg border bg-surface px-3 py-2.5 text-sm ${color}`}>{children}</p>;
}

export function Spinner({ className = "" }: { className?: string }) {
  return (
    <span
      aria-hidden
      className={`inline-block h-4 w-4 animate-spin rounded-full border-2 border-current border-r-transparent ${className}`}
    />
  );
}

export function Logo() {
  return (
    <Link href="/" className="shrink-0 text-xl font-semibold tracking-tight">
      pamoq<span className="text-accent">.</span>
    </Link>
  );
}

// ---- Design system additions -------------------------------------------------------------
// Radii: card 16px (rounded-2xl) with 16-20px padding, so anything nested inside uses ≤ 6px
// (rounded-md). Controls are 8px (rounded-lg); segmented controls nest 6px inside 8px with 2px padding.

export function Card({ className = "", ...props }: ComponentProps<"div">) {
  return <div className={`rounded-2xl border border-line bg-surface p-4 sm:p-5 ${className}`} {...props} />;
}

const BADGE = {
  neutral: "bg-line/60 text-muted",
  accent: "bg-accent/10 text-accent",
  ok: "bg-ok/10 text-ok",
  warn: "bg-warn/10 text-warn",
  bad: "bg-bad/10 text-bad",
};

export function Badge({ tone = "neutral", children, className = "" }: { tone?: keyof typeof BADGE; children: ReactNode; className?: string }) {
  return <span className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${BADGE[tone]} ${className}`}>{children}</span>;
}

// Placeholder shapes while content loads, sized like the content they stand in for
export function Skeleton({ className = "" }: { className?: string }) {
  return <span aria-hidden className={`block animate-pulse rounded-md bg-line/70 ${className}`} />;
}

export function LoadingCards({ count = 3, label = "Loading" }: { count?: number; label?: string }) {
  return (
    <div role="status" aria-label={label} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-4">
          <Skeleton className="h-4 w-1/2" />
          <Skeleton className="h-3 w-1/3" />
        </div>
      ))}
    </div>
  );
}
