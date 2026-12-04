import type { NextConfig } from "next";

const API = process.env.API_URL_INTERNAL ?? "http://localhost:8000";
const isDev = process.env.NODE_ENV === "development";

// Content Security Policy. Static pages can't carry per-request nonces, so inline scripts are
// allowed ('unsafe-inline', the documented non-nonce setup); everything else is locked down:
// no plugins, no third-party scripts, fonts or connections, no framing of pamoq by other sites.
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self'",
  `connect-src 'self'${isDev ? " ws:" : ""}`,
  "frame-src 'none'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
  ...(isDev ? [] : ["upgrade-insecure-requests"]),
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: csp },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  // Browsers only honour HSTS over HTTPS; harmless on localhost
  ...(isDev ? [] : [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains; preload" }]),
];

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  // Production images run the small standalone server (server.js), not `next start` with all of
  // node_modules: much less memory and disk (see apps/web/Dockerfile.prod)
  output: "standalone",
  experimental: {
    // Uploads pass through the /api/v1 rewrite, which buffers bodies up to this size: it must cover
    // the api's 50 MB upload limit, or larger files arrive cut off and the request hangs
    proxyClientMaxBodySize: "52mb",
    // Answers pass through several AI checks; on a local model that can exceed the 30 s default
    proxyTimeout: 180_000,
  },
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
  // There is no landing page here (the marketing site lives elsewhere): the address goes straight
  // to the workspace, which sends signed-out visitors to sign in
  async redirects() {
    return [{ source: "/", destination: "/app", permanent: false }];
  },
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${API}/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
