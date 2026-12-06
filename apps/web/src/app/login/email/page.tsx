import { pageMetadata } from "@/lib/metadata";
import type { Metadata } from "next";
import { AuthShell } from "@/components/auth/auth-shell";
import { ConfirmEmailForm } from "@/components/auth/confirm-email-form";

export const metadata: Metadata = { ...pageMetadata("confirm-email"), robots: { index: false, follow: false } };

export default function ConfirmEmailPage() {
  return <AuthShell><ConfirmEmailForm /></AuthShell>;
}
