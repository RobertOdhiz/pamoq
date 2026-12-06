import { pageMetadata } from "@/lib/metadata";
import type { Metadata } from "next";
import { WorkspaceHome } from "@/components/views/workspace-home";

// Loads its data in the browser after sign-in, so navigations here show a loading state
export const instant = false;

export const metadata: Metadata = pageMetadata("workspace");

export default function Page() {
  return <WorkspaceHome />;
}
