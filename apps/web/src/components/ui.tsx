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

export function Field({ label, hint, ...props }: ComponentProps<"input"> & { label: string; hint?: string }) {
  return (
    <label className="flex flex-col gap-1.5 text-sm">
      <span className="font-medium">{label}</span>
      <input
        className="rounded-lg border border-line bg-surface px-3 py-2.5 text-base outline-none transition focus:border-accent focus:ring-2 focus:ring-accent/20"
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
    <Link href="/" className="text-xl font-semibold tracking-tight">
      pamoq<span className="text-accent">.</span>
    </Link>
  );
}
