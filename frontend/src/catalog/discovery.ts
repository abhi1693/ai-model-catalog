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
          displayName: "AI Model Catalog",
          type: cardType,
          url: base + "/mcp/server-card",
          representativeQueries: [
            "Which models support both vision and tools?",
            "Compare the context limits and token prices of Inkling and GPT OSS on Cerebras.",
            "What would a cached batch request cost under this model’s rate table?",
            "Which provider prices changed since my last check?",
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
        "Search model prices. Free personal use, paid commercial use. https://models.wardnai.dev/legal/terms",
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
