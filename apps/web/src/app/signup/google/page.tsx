import type { Metadata } from "next";
import { AuthShell } from "@/components/auth/auth-shell";
import { FinishSignupForm } from "@/components/auth/finish-signup-form";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("Finish creating your account", "Your Google account is confirmed: choose your country and accept the terms.");

export default function GoogleSignupPage() {
  return <AuthShell><FinishSignupForm method="google" /></AuthShell>;
}
