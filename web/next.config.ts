import type { NextConfig } from "next";

// The browser only talks to this origin; /api/* is proxied to FastAPI so the auth cookie is first-party.
const API_INTERNAL_URL = process.env.API_INTERNAL_URL ?? "http://localhost:8001";

const nextConfig: NextConfig = {
  // Standalone is for the Docker image; the e2e build (own distDir) runs `next start`, which doesn't support it.
  output: process.env.NEXT_DIST_DIR ? undefined : "standalone",
  // Lets a second server (e.g. Playwright's) build into its own folder without clobbering `next dev`.
  distDir: process.env.NEXT_DIST_DIR || ".next",
  poweredByHeader: false,
  // Lets a phone on the same Wi-Fi use `next dev`: trusts the same hosts as the API's ALLOWED_ORIGINS (set by the .bat from .env).
  allowedDevOrigins: (process.env.ALLOWED_ORIGINS ?? "")
    .split(",")
    .map((o) => (URL.canParse(o.trim()) ? new URL(o.trim()).hostname : ""))
    .filter(Boolean),
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Frame-Options", value: "DENY" }, // no embedding in other sites (clickjacking)
          { key: "Content-Security-Policy", value: "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(self), microphone=(), geolocation=(), payment=()" },
          // Browsers ignore this over plain http (local use); on an https deployment it keeps them on https.
          { key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" },
        ],
      },
      // The service worker must always be re-checked, and may control the whole site.
      { source: "/sw.js", headers: [{ key: "Cache-Control", value: "no-cache" }, { key: "Service-Worker-Allowed", value: "/" }] },
    ];
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_INTERNAL_URL}/api/:path*` }];
  },
};

export default nextConfig;
