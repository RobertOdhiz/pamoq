import type { MetadataRoute } from "next";

const SITE = process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000";

// Public pages can be indexed; workspaces and the API proxy never.
export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", allow: ["/", "/login", "/signup", "/status"], disallow: ["/app", "/api"] },
    sitemap: `${SITE}/sitemap.xml`,
  };
}
