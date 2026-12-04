import type { Metadata } from "next";
import { Suspense } from "react";
import { pageMetadata } from "@/lib/metadata";
import { AuthShell } from "@/components/auth/auth-shell";
import { SignupForm } from "@/components/auth/signup-form";

export const metadata: Metadata = pageMetadata("Create your account", "Upload a spreadsheet or connect your tools and get your first dashboard in about a minute.");

export default function SignupPage() {
  return <AuthShell><Suspense><SignupForm /></Suspense></AuthShell>;
}
