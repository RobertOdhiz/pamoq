import { pageMetadata } from "@/lib/metadata";
import type { Metadata } from "next";
import { SettingsView } from "@/components/views/settings-view";

// Loads its data in the browser after sign-in, so navigations here show a loading state
export const instant = false;

export const metadata: Metadata = pageMetadata("settings");

export default function Page() {
  return <SettingsView />;
}
