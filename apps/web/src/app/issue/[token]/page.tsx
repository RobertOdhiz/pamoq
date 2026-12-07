import type { Metadata } from "next";
import { IncidentView } from "@/components/issue-actions";
import { SiteFooter, SiteHeader } from "@/components/site";

export const instant = false;

export const metadata: Metadata = {
  title: "Issue details · pamoq",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default async function Page({ params }: PageProps<"/issue/[token]">) {
  const { token } = await params;
  return <><SiteHeader /><main id="main" className="mx-auto w-full max-w-3xl flex-1 px-4 py-10"><IncidentView token={token} /></main><SiteFooter /></>;
}
