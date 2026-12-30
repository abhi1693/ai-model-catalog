import { publicApiOrigin } from "../api/endpoints";
import { origin } from "./site";

const cardType = "application/mcp-server-card+json";

export async function aiCatalog() {
  const base = await origin();
  return Response.json(
    {
      specVersion: "1.0",
      entries: [
        {
          identifier:
            "urn:air:" + new URL(base).hostname + ":mcp:ai-model-catalog",
          type: cardType,
          url: base + "/mcp/server-card",
          representativeQueries: [
            "What does Cerebras charge for Inkling input and output tokens?",
            "Which models support both vision and tools?",
            "Compare context limits and token prices across providers.",
            "When will a deprecated model shut down and what should replace it?",
          ],
        },
      ],
    },
    { headers: { "Content-Type": "application/ai-catalog+json" } },
  );
}

export async function mcpServerCard() {
  const base = await origin();
  return Response.json(
    {
      $schema:
        "https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json",
      name: "io.github.abhi1693/ai-model-catalog",
      title: "AI Model Catalog",
      description:
        "Read-only search, price comparisons, capabilities and retirement notices for public AI models.",
      version: "1.0.0",
      websiteUrl: base + "/",
      repository: {
        source: "github",
        url: "https://github.com/abhi1693/ai-model-catalog",
      },
      remotes: [
        { type: "streamable-http", url: publicApiOrigin(base) + "/mcp" },
      ],
    },
    { headers: { "Content-Type": cardType } },
  );
}
