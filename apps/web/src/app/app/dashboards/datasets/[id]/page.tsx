import { Suspense } from "react";
import { connection } from "next/server";
import { pageMetadata } from "@/lib/metadata";
import { DatasetView } from "@/components/views/dataset-view";

export const metadata = pageMetadata("dashboard");

async function RequestTime() {
  await connection();
  return null;
}

export default function Page() {
  return (
    <>
      <Suspense fallback={null}><RequestTime /></Suspense>
      <DatasetView dashboardPage />
    </>
  );
}
