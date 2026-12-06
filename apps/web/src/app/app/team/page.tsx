import { pageMetadata } from "@/lib/metadata";
import type { Metadata } from "next";
import { TeamView } from "@/components/views/team-view";

export const metadata: Metadata = pageMetadata("team");

export default function TeamPage() {
  return <TeamView />;
}
