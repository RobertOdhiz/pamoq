"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { Alert, Button, Field, Logo, Spinner } from "@/components/ui";

export function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const signup = mode === "signup";

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const form = Object.fromEntries(new FormData(e.currentTarget));
    try {
      await api(signup ? "/auth/signup" : "/auth/login", {
        method: "POST",
        body: JSON.stringify(form),
      });
      router.push("/app");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-8 px-4 py-12">
      <Logo />
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">
          {signup ? "Create your account" : "Welcome back"}
        </h1>
        <p className="text-muted">
          {signup ? "Free, and you'll see your first dashboard in about a minute." : "Sign in to your workspace."}
        </p>
      </div>
      <form onSubmit={onSubmit} className="flex flex-col gap-4">
        {signup && <Field label="Your name" name="name" autoComplete="name" required />}
        <Field label="Email" name="email" type="email" autoComplete="email" required />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete={signup ? "new-password" : "current-password"}
          minLength={signup ? 8 : undefined}
          hint={signup ? "At least 8 characters" : undefined}
          required
        />
        {signup && (
          <Field label="Company or team" name="workspace" placeholder="Optional" autoComplete="organization" />
        )}
        {error && <Alert>{error}</Alert>}
        <Button type="submit" disabled={busy} className="mt-2 py-3">
          {busy && <Spinner />}
          {signup ? "Create account" : "Sign in"}
        </Button>
      </form>
      <p className="text-sm text-muted">
        {signup ? "Already have an account? " : "New to pamoq? "}
        <Link href={signup ? "/login" : "/signup"} className="font-medium text-accent hover:underline">
          {signup ? "Sign in" : "Create an account"}
        </Link>
      </p>
    </main>
  );
}
