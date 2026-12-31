const fs = require("node:fs");
const path = require("node:path");
const { fromMarkdown } = require("mdast-util-from-markdown");

const repo = "abhi1693/ai-model-catalog";
const api = "https://api.github.com/repos/" + repo + "/releases";
const sections = new Set([
  "Breaking changes",
  "Added",
  "Changed",
  "Fixed",
  "Removed",
  "Find and compare models",
  "Model specifications",
  "Pricing and estimates",
  "Pricing sources",
  "Changes and retirements",
  "API and integrations",
  "Self-hosting",
]);
const allowed = new Set([
  "paragraph",
  "text",
  "strong",
  "emphasis",
  "inlineCode",
  "list",
  "listItem",
]);

// Release bodies are Markdown from GitHub. Never compile them as MDX or HTML.
function validateContent(node) {
  if (
    !allowed.has(node.type) &&
    !(node.type === "link" && node.url.startsWith("https://"))
  ) {
    throw new Error("Unsupported release notes content: " + node.type);
  }
  node.children?.forEach(validateContent);
}

function text(node) {
  return node.value ?? node.children.map(text).join("");
}

function hasContent(node) {
  const value = text(node).trim();
  return (
    value !== "" && !/^(?:none|n\/a|no (?:breaking )?changes)\.?$/i.test(value)
  );
}

function releaseNotes(body) {
  const groups = new Map();
  let current;
  for (const node of fromMarkdown(body ?? "").children) {
    if (node.type === "heading") {
      const name = node.children[0]?.value;
      if (
        node.depth !== 2 ||
        node.children.length !== 1 ||
        node.children[0].type !== "text" ||
        !sections.has(name) ||
        groups.has(name)
      ) {
        throw new Error("Unknown or duplicate release notes section: " + name);
      }
      current = [];
      groups.set(name, current);
      continue;
    }
    if (!current) throw new Error("Release notes must start with a section");
    validateContent(node);
    if (node.type === "list") node.children = node.children.filter(hasContent);
    if (hasContent(node)) current.push(node);
  }
  const result = [];
  for (const [name, content] of groups) {
    if (!content.length) continue;
    const heading = {
      type: "heading",
      depth: 3,
      children: [{ type: "text", value: name }],
    };
    if (name === "Breaking changes") result.unshift(heading, ...content);
    else result.push(heading, ...content);
  }
  return result;
}

async function publishedReleases(tag, request = fetch) {
  const published = new Map();
  for (let page = 1; ; page++) {
    const response = await request(api + "?per_page=100&page=" + page, {
      headers: { Accept: "application/vnd.github+json" },
      redirect: "error",
      signal: AbortSignal.timeout(15000),
    });
    if (!response.ok)
      throw new Error("GitHub releases returned HTTP " + response.status);
    const entries = await response.json();
    if (!Array.isArray(entries))
      throw new Error("Expected a GitHub release list");
    for (const entry of entries) {
      const { tag_name: name, published_at: date } = entry;
      if (entry.draft !== false || entry.prerelease !== false || !date)
        continue;
      if (
        !/^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}$/.test(name) ||
        !/\d/.test(name) ||
        !Number.isFinite(Date.parse(date)) ||
        published.has(name)
      ) {
        throw new Error("Invalid or duplicate release: " + name);
      }
      published.set(name, { tag: name, date, body: entry.body });
    }
    // Only follow pagination on the fixed repository endpoint.
    if (!response.headers.get("link")?.includes('rel="next"')) break;
  }
  const current = published.get(tag);
  if (!current) throw new Error("No published release for " + tag);
  return [...published.values()]
    .filter((item) => item.date <= current.date)
    .sort((a, b) => b.date.localeCompare(a.date));
}

async function releaseHistory(env, request = fetch) {
  if (env.CATALOG_RELEASE)
    return publishedReleases(env.CATALOG_RELEASE, request);
  // Only npm start may read local notes. Static builds never fall back to a draft.
  if (env.NODE_ENV !== "development" || env.npm_lifecycle_event !== "start")
    return [];
  const dir = path.resolve(__dirname, "../../.github/release-notes");
  return fs
    .readdirSync(dir)
    .filter((file) => file.endsWith(".md"))
    .sort((a, b) => b.localeCompare(a, "en", { numeric: true }))
    .map((file) => ({
      tag: path.basename(file, ".md"),
      body: fs.readFileSync(path.join(dir, file), "utf8"),
    }));
}

function versionTitle(tag, date) {
  if (date) {
    return [
      {
        type: "link",
        url: `https://github.com/${repo}/releases/tag/${encodeURIComponent(tag)}`,
        children: [{ type: "text", value: tag }],
      },
      { type: "text", value: " · " + date.slice(0, 10) },
    ];
  }
  return [
    { type: "text", value: tag + " " },
    {
      type: "mdxJsxTextElement",
      name: "span",
      attributes: [
        { type: "mdxJsxAttribute", name: "className", value: "release-draft" },
      ],
      children: [{ type: "text", value: "Draft" }],
    },
  ];
}

function changelog({ releases = [] }) {
  return (tree, file) => {
    if (!file.path?.endsWith("/documentation/changelog.mdx")) return;
    for (const { tag, date, body } of releases) {
      const notes = releaseNotes(body);
      if (!notes.length) continue;
      tree.children.push(
        { type: "heading", depth: 2, children: versionTitle(tag, date) },
        ...notes,
      );
    }
  };
}

module.exports = { changelog, releaseNotes, publishedReleases, releaseHistory };
