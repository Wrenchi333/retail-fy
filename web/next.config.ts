import type { NextConfig } from "next";

// The browser only talks to this origin; /api/* is proxied to FastAPI so the auth cookie is first-party.
const API_INTERNAL_URL = process.env.API_INTERNAL_URL ?? "http://localhost:8001";

const nextConfig: NextConfig = {
  output: "standalone",
  // Lets a second server (e.g. Playwright's) build into its own folder without clobbering `next dev`.
  distDir: process.env.NEXT_DIST_DIR || ".next",
  poweredByHeader: false,
  async headers() {
    return [
      // The service worker must always be re-checked, and may control the whole site.
      { source: "/sw.js", headers: [{ key: "Cache-Control", value: "no-cache" }, { key: "Service-Worker-Allowed", value: "/" }] },
    ];
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_INTERNAL_URL}/api/:path*` }];
  },
};

export default nextConfig;
