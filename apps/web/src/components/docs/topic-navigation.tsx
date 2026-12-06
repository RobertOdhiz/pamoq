"use client";

import Link from "next/link";
import { BookOpen, ChevronDown, Hash } from "lucide-react";
import { useId, useRef, useState } from "react";
import { DOC_GROUPS, docHref } from "@/lib/docs";

type Section = { id: string; title: string };

export function SectionLinks({ sections, onSelect }: { sections: Section[]; onSelect?: () => void }) {
  return (
    <nav aria-label="On this page">
      <p className="mb-2 px-2 text-xs font-semibold uppercase tracking-wider text-muted">On this page</p>
      <ul className="space-y-0.5">
        {sections.map(({ id, title }) => (
          <li key={id}>
            <a href={`#${id}`} onClick={onSelect} className="flex items-start gap-2 rounded-md px-2 py-1.5 text-sm text-muted hover:bg-background hover:text-foreground">
              <Hash className="mt-0.5 size-3.5 shrink-0" aria-hidden />{title}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function TopicNavigation({ slug, sections }: { slug: string; sections: Section[] }) {
  const id = useId();
  const toggle = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);

  return (
    <aside
      className="rounded-xl border border-line bg-surface lg:sticky lg:top-24 lg:max-h-[calc(100dvh-7rem)] lg:self-start lg:overflow-y-auto"
      onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          setOpen(false);
          toggle.current?.focus();
        }
      }}
    >
      <button ref={toggle} type="button" aria-controls={id} aria-expanded={open} onClick={() => setOpen(!open)}
        className="flex min-h-11 w-full items-center gap-2 rounded-xl px-4 py-2.5 text-left text-sm font-medium lg:hidden">
        <BookOpen className="size-4 text-accent" aria-hidden />
        Browse guides
        <ChevronDown className={`ml-auto size-4 transition-transform ${open ? "rotate-180" : ""}`} aria-hidden />
      </button>
      <div id={id} className={`${open ? "block" : "hidden"} border-t border-line p-3 lg:block lg:border-0`}>
        <nav aria-label="Documentation topics" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-1">
          {DOC_GROUPS.map((group) => (
            <div key={group.title}>
              <p className="mb-1.5 px-2 text-xs font-semibold uppercase tracking-wider text-muted">{group.title}</p>
              <ul className="space-y-0.5">
                {group.pages.map((page) => {
                  const active = page.slug === slug;
                  return (
                    <li key={page.slug}>
                      <Link href={docHref(page.slug)} aria-current={active ? "page" : undefined} onClick={() => setOpen(false)}
                        className={`block rounded-md px-2 py-1.5 text-sm ${active ? "bg-accent/10 font-semibold text-accent" : "text-muted hover:bg-background hover:text-foreground"}`}>
                        {page.title}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>
        <div className="mt-4 border-t border-line pt-3 xl:hidden">
          <SectionLinks sections={sections} onSelect={() => setOpen(false)} />
        </div>
      </div>
    </aside>
  );
}
