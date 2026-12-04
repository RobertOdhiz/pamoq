import type { Metadata } from "next";
import { pageMetadata } from "@/lib/metadata";
import { ServiceStatus } from "@/components/service-status";
import { SiteFooter, SiteHeader } from "@/components/site";

export const metadata: Metadata = pageMetadata("System status", "Live health of pamoq’s database, analytics engine and AI model.");

export default function StatusPage() {
  return (
    <div className="flex flex-1 flex-col">
      <SiteHeader />
      <main id="main" tabIndex={-1} className="mx-auto flex outline-none w-full max-w-3xl flex-1 flex-col gap-8 px-4 py-12 sm:px-8 lg:py-16">
        <div className="flex flex-col gap-2">
          <h1 className="text-3xl font-semibold tracking-tight">System status</h1>
          <p className="text-muted">Live health of the services behind pamoq. This page refreshes on its own.</p>
        </div>
        <ServiceStatus />
      </main>
      <SiteFooter />
    </div>
  );
}
