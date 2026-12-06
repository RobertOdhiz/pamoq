import { pageMetadata } from "@/lib/metadata";
import type { Metadata } from "next";
import { CompareView } from "@/components/views/compare-view";

// Loads its data in the browser after sign-in, so navigations here show a loading state
export const instant = false;

export const metadata: Metadata = pageMetadata("compare");

export default function Page() {
  return <CompareView />;
}
