import type { Metadata } from "next";
import { DOC_GROUPS } from "@/lib/docs";

export const OG_SIZE = { width: 1200, height: 630 };

export type ShareCard = { title: string; description: string; category: string };

export const SHARE_CARDS: Record<string, ShareCard> = {
  home: { title: "Turn your data into clear answers.", description: "Connect your data, build dashboards, and ask questions in plain language.", category: "Data analytics for teams" },
  demo: { title: "Kenya Branch Sales demo", description: "Explore a sample sales dashboard and see how pamoq answers a question about the data.", category: "Sample dashboard" },
  login: { title: "Sign in", description: "Sign in to your pamoq workspace.", category: "Account" },
  "confirm-email": { title: "Confirm your email", description: "Confirm your email to sign in to pamoq.", category: "Account" },
  signup: { title: "Create your account", description: "Connect your data and build your first dashboard.", category: "Account" },
  "signup-email": { title: "Finish creating your account", description: "Set up your pamoq workspace.", category: "Account" },
  "signup-google": { title: "Finish setting up your Google sign-up", description: "Choose your country and accept the terms to finish signing up.", category: "Account" },
  status: { title: "System status", description: "Check the live health of pamoq’s analytics and AI services.", category: "Service status" },
  privacy: { title: "Privacy policy", description: "What pamoq collects, how it uses data, and what rights you have.", category: "Legal" },
  terms: { title: "Terms of use", description: "The rules for your account, your data and acceptable use of pamoq.", category: "Legal" },
  cookies: { title: "Cookie policy", description: "Which cookies pamoq uses and how you can control them.", category: "Legal" },
  workspace: { title: "Your data", description: "Open your private pamoq workspace.", category: "Private workspace" },
  "add-data": { title: "Add data", description: "Upload a file or connect a data source in your workspace.", category: "Private workspace" },
  connections: { title: "Connections", description: "Manage your connected data sources and sync schedules.", category: "Private workspace" },
  compare: { title: "Compare datasets", description: "See how datasets connect and compare them side by side.", category: "Private workspace" },
  settings: { title: "Settings", description: "Manage your pamoq account and workspace preferences.", category: "Private workspace" },
  team: { title: "Workspace team", description: "Manage members and invitations in your workspace.", category: "Private workspace" },
  dashboard: { title: "Dashboard", description: "Sign in to open this private dashboard in pamoq.", category: "Private workspace" },
  ...Object.fromEntries(DOC_GROUPS.flatMap(({ title, pages }) => pages.map((page) => [
    docCardKey(page.slug),
    { title: page.title, description: page.description, category: `Docs / ${title}` },
  ]))),
};

export function docCardKey(slug: string) {
  return slug ? `docs-${slug}` : "docs";
}

export function pageMetadata(key: string): Metadata {
  const { title, description } = SHARE_CARDS[key];
  const socialTitle = key === "home" ? `pamoq · ${title}` : `${title} · pamoq`;
  const image = { url: `/share/${key}/card.png`, alt: socialTitle, type: "image/png", ...OG_SIZE };

  return {
    title,
    description,
    openGraph: { title: socialTitle, description, type: "website", siteName: "pamoq", locale: "en", images: [image] },
    twitter: { title: socialTitle, description, card: "summary_large_image", images: [image] },
  };
}
