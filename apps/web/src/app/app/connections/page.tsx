import type { Metadata } from "next";
import { ConnectionsView } from "@/components/views/connections-view";

// Loads its data in the browser after sign-in, so navigations here show a loading state
export const instant = false;

export const metadata: Metadata = { title: "Connections" };

export default function Page() {
  return <ConnectionsView />;
}
