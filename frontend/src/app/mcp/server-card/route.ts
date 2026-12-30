import { origin } from "../../../catalog/site";
import { publicApiOrigin } from "../../../api/endpoints";

export async function GET() {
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
    { headers: { "Content-Type": "application/mcp-server-card+json" } },
  );
}
