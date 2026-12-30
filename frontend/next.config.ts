import type { NextConfig } from "next";
import { networkInterfaces } from "node:os";

const config: NextConfig = {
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
  experimental: { agentUpgrade: false },
  async headers() {
    return [
      {
        source: "/:path*",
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
