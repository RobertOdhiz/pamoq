import { Suspense } from "react";
import { connection } from "next/server";
import { pageMetadata } from "@/lib/metadata";
import { ConnectionDashboardView } from "@/components/views/connection-dashboard-view";

export const metadata = pageMetadata("dashboard");

async function RequestTime() {
  await connection();
  return null;
}

export default function Page() {
  return (
    <>
      <Suspense fallback={null}><RequestTime /></Suspense>
      <ConnectionDashboardView />
    </>
  );
}
