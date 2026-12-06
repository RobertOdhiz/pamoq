import type { Metadata } from "next";
import { pageMetadata } from "@/lib/metadata";
import { Suspense } from "react";
import { AuthShell } from "@/components/auth/auth-shell";
import { LoginForm } from "@/components/auth/login-form";

export const metadata: Metadata = pageMetadata("login");

export default function LoginPage() {
  return <AuthShell><Suspense><LoginForm /></Suspense></AuthShell>;
}
