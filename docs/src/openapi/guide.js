// The contract owns the routes, parameters and schemas. These small response
// excerpts illustrate the fields a reader needs, in sidebar order.
const inkling = { provider: "cerebras", upstream_id: "inkling-2-small" };
const provider = { provider: inkling.provider };
const comparison = [inkling, { ...provider, upstream_id: "gpt-oss-120b" }];
const retired = { provider: "openai", upstream_id: "gpt-4o" };

module.exports = {
  Models: {
    searchModels: {
      title: "Search models",
      inputs: {
        ...provider,
        q: "inkling",
        capability: ["tools", "vision"],
        limit: 5,
      },
      excerpt: { results: [inkling], has_more: false },
    },
    getModel: {
      title: "Get model",
      inputs: inkling,
      excerpt: {
        models: [
          {
            ...inkling,
            prices: { input: "0.19000000", output: "1.50000000" },
            pricing_status: "complete",
            priced_components: ["text_input", "text_output"],
            missing_components: [],
          },
        ],
      },
    },
    getChangesRss: {
      title: "Subscribe to changes",
      inputs: { provider: "cerebras", kind: "price" },
      excerpt:
        '<rss version="2.0">\n  <channel>\n    <title>AI Model Catalog · cerebras · Pricing</title>\n    <link>https://models.wardnai.dev/changes?provider=cerebras&amp;kind=price</link>\n    <description>Observed changes to public model prices, capabilities, limits and availability.</description>\n  </channel>\n</rss>',
    },
    listChanges: {
      title: "List changes",
      inputs: { ...inkling, kind: "price", limit: 5 },
      excerpt: { items: [], has_more: false, last_price_change: null },
    },
    estimateCost: {
      title: "Estimate cost",
      inputs: { ...inkling, input_tokens: 1000, output_tokens: 200 },
      excerpt: {
        ...inkling,
        currency: "USD",
        total: "0.00049000",
        warnings: [],
      },
    },
    compareModels: {
      title: "Compare models",
      inputs: { ids: comparison.map((m) => m.provider + "/" + m.upstream_id) },
      excerpt: { models: comparison },
    },
    browseCatalog: {
      title: "Browse catalog",
      inputs: { ...provider, q: "inkling", limit: 10 },
      excerpt: { models: [inkling] },
    },
    getMetadata: {
      title: "Get model metadata",
      excerpt: { "openai/gpt-oss-120b": { id: "openai/gpt-oss-120b" } },
    },
  },
  Providers: {
    getProviders: {
      title: "List providers",
      description:
        "Find a provider ID and its model count. Use the ID in provider and model lookups.",
      excerpt: [{ id: "cerebras", name: "Cerebras" }],
    },
    getProvider: {
      title: "Get provider",
      description:
        "Read one provider’s models, source checks and metadata in a single response.",
      inputs: provider,
      excerpt: { schema_version: 1, models: [provider] },
    },
    getPaths: {
      title: "List model IDs",
      excerpt: { cerebras: ["inkling-2-small", "gpt-oss-120b"] },
    },
  },
  Deprecations: {
    getDeprecations: {
      title: "List deprecations",
      description:
        "Find listings marked deprecated or retired. Use an exact lookup for the notice and replacement IDs.",
      excerpt: { models: [{ status: "deprecated" }] },
    },
    findReplacements: {
      title: "Find replacements",
      inputs: retired,
      excerpt: { ...retired, status: "deprecated" },
    },
  },
  Downloads: {
    getCatalog: {
      title: "Download catalog",
      excerpt: { schema_version: 1, sources: [{ name: "Cerebras" }] },
    },
    getIndex: {
      title: "Get change index",
      excerpt: {
        schema_version: 1,
        providers: { cerebras: { path: "/v1/shards/cerebras.json" } },
      },
    },
    getShard: {
      title: "Get provider shard",
      inputs: provider,
      excerpt: { schema_version: 1, provider: { id: "cerebras" } },
    },
    getSchema: {
      title: "Get catalog schema",
      description:
        "Validate a catalog snapshot against its JSON Schema. Download OpenAPI to inspect the HTTP operations.",
      excerpt: { title: "Catalog", type: "object" },
    },
  },
};
