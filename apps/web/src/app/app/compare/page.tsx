import type { Metadata } from "next";
import { CompareView } from "@/components/views/compare-view";

// Loads its data in the browser after sign-in, so navigations here show a loading state
export const instant = false;

export const metadata: Metadata = {
  title: "Compare",
  description: "Ask across your datasets, see how they connect, and compare them side by side.",
};

export default function Page() {
  return <CompareView />;
}
