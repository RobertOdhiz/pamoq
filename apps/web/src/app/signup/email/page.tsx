import type { Metadata } from "next";
import { AuthShell } from "@/components/auth/auth-shell";
import { FinishSignupForm } from "@/components/auth/finish-signup-form";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("Finish creating your account", "Set up your pamoq workspace.");

export default function EmailSignupPage() {
  return <AuthShell><FinishSignupForm method="email" /></AuthShell>;
}
