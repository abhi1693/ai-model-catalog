import { origin } from "../../../catalog/site";

export async function GET() {
  const base = await origin();
  return Response.json(
    {
      specVersion: "1.0",
      entries: [
        {
          identifier:
            "urn:air:" + new URL(base).hostname + ":mcp:ai-model-catalog",
          type: "application/mcp-server-card+json",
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
