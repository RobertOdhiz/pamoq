import type { Metadata } from "next";
import { SessionShell } from "@/components/session";

// Workspaces are private: never index them
export const metadata: Metadata = { robots: { index: false, follow: false } };

// The signed-in area loads the user and their data in the browser (SessionShell),
// so navigations into it are allowed to show a loading state instead of being instant.
export const instant = false;

export default function AppLayout({ children }: LayoutProps<"/app">) {
  return <SessionShell>{children}</SessionShell>;
}
