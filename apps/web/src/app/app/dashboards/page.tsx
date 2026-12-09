import type { Metadata } from "next";
import { DashboardsView } from "@/components/views/dashboards-view";

export const metadata: Metadata = { title: "Dashboards" };

export default function Page() {
  return <DashboardsView />;
}
