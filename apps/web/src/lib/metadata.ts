import type { Metadata } from "next";

// A page's title and description, carried into its link previews too. Without this, every page's
// Open Graph / Twitter description would fall back to the homepage's.
export function pageMetadata(title: string, description: string): Metadata {
  return {
    title,
    description,
    openGraph: { title: `${title} · pamoq`, description },
    twitter: { title: `${title} · pamoq`, description },
  };
}
