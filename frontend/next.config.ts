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
  experimental: { agentUpgrade: false },
  async headers() {
    return [
      {
        // A Markdown response supplies its own canonical Link header.
        source: "/((?!markdown/|.*\\.md$).*)",
        missing: [{ type: "header", key: "accept", value: markdown }],
        headers: [
          {
            key: "Link",
            value:
              '</llms.txt>; rel="describedby"; type="text/plain", </.well-known/ai-catalog.json>; rel="alternate"; type="application/ai-catalog+json"',
          },
        ],
      },
    ];
  },
};

export default config;
