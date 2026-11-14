import type { NextConfig } from "next";

const API = process.env.API_URL_INTERNAL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // The browser only ever talks to the web app; /api/v1/* is proxied to the pamoq API.
  // Same origin means the httpOnly session cookie just works.
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${API}/:path*` }];
  },
};

export default nextConfig;
