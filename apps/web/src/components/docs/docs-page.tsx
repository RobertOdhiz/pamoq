import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { SiteFooter, SiteHeader } from "@/components/site";
import { DOCS, docHref } from "@/lib/docs";

export type DocSection = { id: string; title: string; body: ReactNode };

// One help page: all pages on the left, this page's sections on the right (wide screens), prose in the middle.
export function DocsPage({ slug, intro, sections }: { slug: string; intro: ReactNode; sections: DocSection[] }) {
  const i = DOCS.findIndex((d) => d.slug === slug);
  const page = DOCS[i];
  const prev = DOCS[i - 1];
  const next = DOCS[i + 1];
  return (
    <div className="flex flex-1 flex-col">
      <SiteHeader />
      <main id="main" tabIndex={-1} className="mx-auto grid w-full max-w-7xl flex-1 gap-10 px-4 py-10 outline-none sm:px-8 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-12 lg:py-14 xl:grid-cols-[13rem_minmax(0,1fr)_12rem]">
        <nav aria-label="Help topics" className="lg:sticky lg:top-24 lg:self-start">
          <span className="mb-2 block text-xs font-medium uppercase tracking-wide text-muted">Help</span>
          <ul className="flex flex-wrap gap-1 lg:flex-col">
            {DOCS.map((d) => (
              <li key={d.slug}>
                <Link href={docHref(d.slug)} aria-current={d.slug === slug ? "page" : undefined}
                  className={`block rounded-md px-2.5 py-1.5 text-sm ${d.slug === slug ? "bg-surface font-medium text-foreground" : "text-muted hover:bg-surface hover:text-foreground"}`}>
                  {d.title}
                </Link>
              </li>
            ))}
          </ul>
        </nav>

        <article className="flex min-w-0 max-w-3xl flex-col gap-12">
          <header className="flex flex-col gap-3 border-b border-line pb-8">
            <h1 className="text-3xl font-semibold tracking-tight text-balance sm:text-4xl">{page.title}</h1>
            <div className="text-lg leading-relaxed text-muted text-pretty">{intro}</div>
          </header>
          {sections.map((s) => (
            <section key={s.id} id={s.id} className="flex scroll-mt-24 flex-col gap-4">
              <h2 className="text-xl font-semibold text-balance">{s.title}</h2>
              <div className="docs-prose flex flex-col gap-4 leading-relaxed text-foreground/90">{s.body}</div>
            </section>
          ))}
          <nav aria-label="Previous and next topic" className="grid gap-3 border-t border-line pt-8 sm:grid-cols-2">
            {prev ? (
              <Link href={docHref(prev.slug)} className="flex flex-col gap-1 rounded-xl border border-line p-4 hover:border-accent/60">
                <span className="flex items-center gap-1 text-xs text-muted"><ArrowLeft className="h-3.5 w-3.5" aria-hidden /> Previous</span>
                <span className="font-medium">{prev.title}</span>
              </Link>
            ) : <span />}
            {next && (
              <Link href={docHref(next.slug)} className="flex flex-col items-end gap-1 rounded-xl border border-line p-4 text-right hover:border-accent/60">
                <span className="flex items-center gap-1 text-xs text-muted">Next <ArrowRight className="h-3.5 w-3.5" aria-hidden /></span>
                <span className="font-medium">{next.title}</span>
              </Link>
            )}
          </nav>
        </article>

        <aside className="hidden xl:sticky xl:top-24 xl:block xl:self-start">
          <nav aria-label="On this page" className="flex flex-col gap-1 text-sm">
            <span className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">On this page</span>
            {sections.map((s) => (
              <a key={s.id} href={`#${s.id}`} className="rounded-md px-2 py-1 text-muted hover:text-foreground">{s.title}</a>
            ))}
          </nav>
        </aside>
      </main>
      <SiteFooter />
    </div>
  );
}

// Small building blocks for help text
export function Steps({ children }: { children: ReactNode }) {
  return <ol className="flex list-decimal flex-col gap-2 pl-5 marker:font-medium marker:text-muted">{children}</ol>;
}

export function Note({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warn" }) {
  return (
    <div className={`rounded-xl border px-4 py-3 text-sm ${tone === "warn" ? "border-warn/40 bg-warn/5" : "border-line bg-surface"}`}>{children}</div>
  );
}

export function Code({ children }: { children: ReactNode }) {
  return <code className="rounded bg-surface px-1.5 py-0.5 font-mono text-[0.9em]">{children}</code>;
}

export function Block({ children }: { children: string }) {
  return <pre className="overflow-x-auto rounded-xl border border-line bg-surface p-4 font-mono text-sm leading-relaxed">{children}</pre>;
}

export function Ui({ children }: { children: ReactNode }) {
  return <strong className="font-semibold text-foreground">{children}</strong>;
}
