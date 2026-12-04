import type { MetadataRoute } from "next";
import { DOCS, docHref } from "@/lib/docs";

const SITE = process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000";

export default function sitemap(): MetadataRoute.Sitemap {
  return ["", "/signup", "/login", "/status", ...DOCS.map((d) => docHref(d.slug))].map((path) => ({
    url: `${SITE}${path}`,
    changeFrequency: "monthly",
    priority: path === "" ? 1 : 0.5,
  }));
}
