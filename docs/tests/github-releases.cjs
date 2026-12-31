// Preloaded only by the Playwright docs server. Keep release builds offline in CI.
const upstream = globalThis.fetch;
globalThis.fetch = async (url, options) => {
  if (
    String(url) !==
    "https://api.github.com/repos/abhi1693/ai-model-catalog/releases?per_page=100&page=1"
  ) {
    return upstream(url, options);
  }
  const release = {
    tag_name: "v1.2.0",
    published_at: "2024-04-03T10:00:00Z",
    draft: false,
    prerelease: false,
    body: "## Breaking changes\n\n- Use `new_field` in place of `old_field`.\n\n## Fixed\n\n- Keep model selections when changing providers.",
  };
  return Response.json([
    { ...release, tag_name: "v1.3.0", draft: true, body: "Hidden draft" },
    {
      ...release,
      tag_name: "v0.0.1",
      published_at: "2024-04-02T10:00:00Z",
      body: require("node:fs").readFileSync(
        require("node:path").resolve(
          __dirname,
          "../../.github/release-notes/v0.0.1.md",
        ),
        "utf8",
      ),
    },
    {
      ...release,
      tag_name: "v1.0.0",
      published_at: "2024-04-02T11:00:00Z",
      body: "## Breaking changes\n\nNone.\n\n## Removed",
    },
    release,
  ]);
};
