import type { NextConfig } from "next";
import { networkInterfaces } from "node:os";

const config: NextConfig = {
  productionBrowserSourceMaps: process.env.BROWSER_COVERAGE === "1",
  devIndicators: false,
  allowedDevOrigins: [
    ...Object.values(networkInterfaces()).flatMap(
      (addresses) =>
        addresses
          ?.filter((address) => address.family === "IPv4")
          .map((address) => address.address) ?? [],
    ),
  ],
  agentRules: false,
  // Keep the original server address for internal Markdown rewrites.
  skipProxyUrlNormalize: true,
  experimental: { agentUpgrade: false },
  async headers() {
    return [
      {
        // A Markdown response supplies its own canonical Link header.
        source: "/((?!markdown/|.*\\.md$).*)",
        missing: [
          { type: "header", key: "accept", value: ".*text/markdown.*" },
        ],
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
