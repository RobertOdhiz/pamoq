import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { SiteFooter, SiteHeader } from "@/components/site";
import { SectionLinks, TopicNavigation } from "@/components/docs/topic-navigation";
import { DOCS, DOC_GROUPS, docHref } from "@/lib/docs";

export type DocSection = { id: string; title: string; body: ReactNode };

// One help page: all pages on the left, this page's sections on the right (wide screens), prose in the middle.
export function DocsPage({ slug, intro, sections }: { slug: string; intro: ReactNode; sections: DocSection[] }) {
  const i = DOCS.findIndex((d) => d.slug === slug);
  const page = DOCS[i];
  const group = DOC_GROUPS.find(({ pages }) => pages.includes(page));
  const anchors = sections.map(({ id, title }) => ({ id, title }));
  const prev = DOCS[i - 1];
  const next = DOCS[i + 1];
  return (
    <div className="flex flex-1 flex-col">
      <SiteHeader />
      <main id="main" tabIndex={-1} className="mx-auto grid w-full max-w-7xl flex-1 gap-6 px-4 py-6 outline-none sm:px-8 lg:grid-cols-[14rem_minmax(0,1fr)] lg:gap-8 lg:py-14 xl:grid-cols-[14rem_minmax(0,1fr)_12rem]">
        <TopicNavigation key={slug} slug={slug} sections={anchors} />

        <article className="flex min-w-0 max-w-3xl flex-col gap-12">
          <header className="flex flex-col gap-3 border-b border-line pb-8">
            <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-2 text-sm text-muted">
              {slug && <><Link href="/docs" className="hover:text-accent">Docs</Link><span aria-hidden>/</span></>}
              <span>{group?.title}</span>
            </nav>
            <h1 className="text-3xl font-semibold tracking-tight text-balance sm:text-4xl">{page.title}</h1>
            <div className="text-lg leading-relaxed text-muted text-pretty">{intro}</div>
          </header>
          {sections.map((s) => (
            <section key={s.id} id={s.id} tabIndex={-1} className="flex scroll-mt-24 flex-col gap-4 border-b border-line pb-8 last-of-type:border-0 last-of-type:pb-0">
              <h2 className="text-2xl font-semibold tracking-tight text-balance">{s.title}</h2>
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

        <aside className="hidden xl:sticky xl:top-24 xl:block xl:max-h-[calc(100dvh-7rem)] xl:self-start xl:overflow-y-auto">
          <SectionLinks sections={anchors} />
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

export function DocTable({ children }: { children: ReactNode }) {
  return (
    <div role="region" aria-label="Scrollable table" tabIndex={0}
      className="min-w-0 overflow-x-auto rounded-lg border border-line bg-surface px-3 focus-visible:outline-offset-[-3px]">
      <table className="min-w-104">{children}</table>
    </div>
  );
}

export function Block({ children, label, placeholders = [], hint }: {
  children: string;
  label: string;
  placeholders?: string[];
  hint?: string;
}) {
  const pattern = placeholders.length
    ? new RegExp(`(${placeholders.map((value) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "g")
    : null;

  return (
    <figure className="min-w-0 overflow-hidden rounded-xl border border-line bg-surface">
      <figcaption className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 border-b border-line px-4 py-2.5 text-sm">
        <span className="font-semibold">{label}</span>
        {hint && <span className="text-xs text-muted">{hint}</span>}
      </figcaption>
      <pre tabIndex={0} aria-label={label} className="overflow-x-auto bg-[#151422] px-4 py-4 font-mono text-sm leading-7 text-[#eeedfa] focus-visible:outline-offset-[-3px]">
        <code>{pattern ? children.split(pattern).map((part, index) => index % 2
          ? <mark key={index} className="rounded-sm bg-[#47341e] text-[#ffda91] underline decoration-dotted underline-offset-4">{part}</mark>
          : part) : children}</code>
      </pre>
    </figure>
  );
}

export function Ui({ children }: { children: ReactNode }) {
  return <strong className="font-semibold text-foreground">{children}</strong>;
}
