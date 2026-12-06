import { pageMetadata } from "@/lib/metadata";
import type { Metadata } from "next";
import { Suspense } from "react";
import { AddDataView } from "@/components/views/add-data-view";

// Loads its data in the browser after sign-in, so navigations here show a loading state
export const instant = false;

export const metadata: Metadata = pageMetadata("add-data");

export default function Page() {
  return <Suspense><AddDataView /></Suspense>;
}
