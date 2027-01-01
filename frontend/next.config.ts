import type { NextConfig } from "next";
import { readdirSync } from "node:fs";
import { networkInterfaces } from "node:os";

// Accept a Markdown media range, except when the client gave it zero weight.
const markdown = String.raw`(?:.*,)?\s*[Tt][Ee][Xx][Tt]/[Mm][Aa][Rr][Kk][Dd][Oo][Ww][Nn](?=\s*(?:;|,|$))(?![^,]*;\s*[Qq]=0(?:\.0*)?\s*(?:;|,|$)).*`;

const config: NextConfig = {
  output: process.env.NEXT_STANDALONE === "1" ? "standalone" : undefined,
  productionBrowserSourceMaps: process.env.BROWSER_COVERAGE === "1",
  devIndicators: false,
  env: {
    // The live directory can gain providers between web releases.
    CATALOG_LOGOS: readdirSync("public/logos")
      .filter((file) => /^[A-Za-z0-9][A-Za-z0-9._-]*\.svg$/.test(file))
      .map((file) => file.slice(0, -4))
      .sort()
      .join(","),
  },
  turbopack: {
    resolveAlias: {
      "../build/polyfills/polyfill-module": {
        browser: "./src/url-can-parse.ts",
      },
    },
  },
  // Use the transport's redacted events in development instead of raw URL logs.
  logging: { incomingRequests: false, browserToTerminal: true },
  allowedDevOrigins: Object.values(networkInterfaces()).flatMap(
    (addresses) =>
      addresses
        ?.filter((address) => address.family === "IPv4")
        .map((address) => address.address) ?? [],
  ),
  agentRules: false,
  async rewrites() {
    return [
      { source: "/models/:path+.md", destination: "/markdown/:path+" },
      {
        source: "/models/:path+",
        has: [{ type: "header", key: "accept", value: markdown }],
        missing: [{ type: "header", key: "rsc" }],
        destination: "/markdown/:path+",
      },
    ];
  },
  experimental: { agentUpgrade: false, inlineCss: true, cssChunking: "graph" },
  async headers() {
    return [
      // Public pages must revalidate on a normal load. Keep them eligible
      // for browser history restoration without enabling shared caching.
      ...[
        "/",
        "/providers/:path*",
        "/deprecations",
        "/changes",
        "/models/:path+",
        "/legal/:path+",
      ].map((source) => ({
        source,
        headers: [
          {
            key: "Cache-Control",
            value: "private, no-cache, max-age=0, must-revalidate",
          },
        ],
      })),
      {
        // A Markdown response supplies its own canonical Link header.
        source: "/((?!markdown/|.*\\.md$).*)",
        missing: [{ type: "header", key: "accept", value: markdown }],
        headers: [
          {
            key: "Link",
            value:
              '</llms.txt>; rel="describedby"; type="text/plain", </.well-known/ard.json>; rel="ard", </.well-known/ai-catalog.json>; rel="alternate"; type="application/ai-catalog+json"',
          },
        ],
      },
    ];
  },
};

export default config;
