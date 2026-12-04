import type { ReactNode } from "react";
import { SiteFooter, SiteHeader } from "@/components/site";
import { LEGAL_UPDATED } from "@/lib/legal";

export type LegalSection = { id: string; title: string; body: ReactNode };

// Long-form legal text: readable measure, a contents list, anchors for every section.
export function LegalPage({ title, intro, version, sections }:
  { title: string; intro: ReactNode; version: string; sections: LegalSection[] }) {
  return (
    <div className="flex flex-1 flex-col">
      <SiteHeader />
      <main id="main" tabIndex={-1} className="mx-auto grid outline-none w-full max-w-6xl flex-1 gap-10 px-4 py-12 sm:px-8 lg:grid-cols-[14rem_1fr] lg:gap-16 lg:py-16">
        <aside className="lg:sticky lg:top-24 lg:self-start">
          <nav aria-label="On this page" className="flex flex-col gap-1 text-sm">
            <span className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">On this page</span>
            {sections.map((s) => (
              <a key={s.id} href={`#${s.id}`} className="rounded-md px-2 py-1 text-muted hover:bg-surface hover:text-foreground">{s.title}</a>
            ))}
          </nav>
        </aside>
        <article className="flex max-w-3xl flex-col gap-10">
          <header className="flex flex-col gap-3 border-b border-line pb-8">
            <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">{title}</h1>
            <p className="text-sm text-muted">Last updated {LEGAL_UPDATED} · Version {version}</p>
            <div className="text-lg leading-relaxed text-muted">{intro}</div>
          </header>
          {sections.map((s) => (
            <section key={s.id} id={s.id} className="flex scroll-mt-24 flex-col gap-3">
              <h2 className="text-xl font-semibold">{s.title}</h2>
              <div className="legal-prose flex flex-col gap-3 leading-relaxed text-foreground/90">{s.body}</div>
            </section>
          ))}
        </article>
      </main>
      <SiteFooter />
    </div>
  );
}
