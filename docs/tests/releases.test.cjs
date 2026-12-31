const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {
  changelog,
  releaseNotes,
  publishedReleases,
  releaseHistory,
} = require("../src/releases");

const api = "https://api.github.com/repos/abhi1693/ai-model-catalog/releases";
const draft = fs.readFileSync(
  path.join(__dirname, "../../.github/release-notes/v0.0.1.md"),
  "utf8",
);
function release(n, fields = {}) {
  return {
    tag_name: "v1.0." + n,
    published_at: "2020-01-0" + n + "T13:01:00Z",
    body: "## Breaking changes\n\nNone.\n\n## Fixed\n\n- Visible fix " + n,
    draft: false,
    prerelease: false,
    ...fields,
  };
}

test("only the development server previews prepared versions, without publication dates or tag links", async () => {
  const development = { NODE_ENV: "development", npm_lifecycle_event: "start" };
  const releases = await releaseHistory(development);
  const files = fs
    .readdirSync(path.join(__dirname, "../../.github/release-notes"))
    .filter((file) => file.endsWith(".md"));
  assert.deepEqual(
    releases.map((entry) => entry.tag + ".md").sort(),
    files.sort(),
  );
  const doc = { children: [] };
  changelog({ releases })(doc, { path: "/documentation/changelog.mdx" });
  const version = doc.children.find(
    (node) => node.depth === 2 && node.children[0].value?.startsWith("v0.0.1 "),
  );
  const [tag, badge] = version.children;
  assert.equal(tag.value.trim(), "v0.0.1");
  assert.equal(badge.name, "span");
  assert.equal(badge.attributes[0].value, "release-draft");
  assert.equal(badge.children[0].value, "Draft");
  assert.match(JSON.stringify(doc), /Compare up to five listings/);
  for (const env of [
    {},
    { ...development, npm_lifecycle_event: "build" },
    { ...development, NODE_ENV: "production" },
  ]) {
    assert.deepEqual(await releaseHistory(env), []);
  }
  await assert.rejects(
    releaseHistory({ ...development, CATALOG_RELEASE: "v0.0.1" }, async () =>
      Response.json([]),
    ),
    /No published release/,
  );
});

test("the prepared notes use public sections and stay out of ordinary builds", async () => {
  const notes = releaseNotes(draft);
  assert.equal(notes[0].depth, 3);
  assert.ok(notes.length > 1);
  assert.doesNotMatch(draft, /breaking changes|^none\.?$/im);
  const doc = { children: [] };
  await changelog({})(doc, {
    path: "/docs/content/documentation/changelog.mdx",
  });
  assert.equal(
    doc.children.some((node) => node.type === "heading"),
    false,
  );
  assert.doesNotMatch(JSON.stringify(doc), /Compare up to five/);
});

test("a release build includes only published versions through the requested tag, newest first", async () => {
  const requests = [];
  const releases = await publishedReleases("v1.0.3", async (url, options) => {
    requests.push(String(url));
    assert.equal(options.redirect, "error");
    if (requests.length === 1)
      return Response.json(
        [
          release(4),
          release(5, { draft: true, body: "Private draft" }),
          release(3, { body: draft }),
          release(2, { prerelease: true }),
          release(6, { published_at: null }),
        ],
        { headers: { link: '<https://other.invalid/api>; rel="next"' } },
      );
    return Response.json([release(1)]);
  });
  assert.deepEqual(requests, [
    api + "?per_page=100&page=1",
    api + "?per_page=100&page=2",
  ]);
  const doc = { children: [] };
  const insert = changelog({ releases });
  insert(doc, { path: "/other.mdx" });
  assert.equal(doc.children.length, 0);
  insert(doc, { path: "/documentation/changelog.mdx" });
  const headings = doc.children.filter((node) => node.depth === 2);
  assert.deepEqual(
    headings.map((h) => h.children[0].children[0].value),
    ["v1.0.3", "v1.0.1"],
  );
  assert.equal(
    headings[0].children[0].url,
    "https://github.com/abhi1693/ai-model-catalog/releases/tag/v1.0.3",
  );
  assert.match(headings[0].children[1].value, /2020-01-03/);
  assert.doesNotMatch(JSON.stringify(doc), /release-draft|Local preview/);
  assert.doesNotMatch(JSON.stringify(doc), /Private draft|Visible fix [246]/);
});

test("a release build fails closed on unpublished tags, incomplete history and GitHub errors", async () => {
  for (const rows of [
    [],
    [release(1, { draft: true })],
    [release(1, { prerelease: true })],
    [release(1, { published_at: null })],
    [release(1, { published_at: "bad" })],
    [release(1), release(1)],
    { message: "bad response" },
  ]) {
    await assert.rejects(
      publishedReleases("v1.0.1", async () => Response.json(rows)),
    );
  }
  await assert.rejects(
    publishedReleases(
      "v1.0.1",
      async () => new Response(null, { status: 403 }),
    ),
    /403/,
  );
  await assert.rejects(
    publishedReleases("master", async () =>
      Response.json([release(1, { tag_name: "master" })]),
    ),
  );
});

test("empty sections and empty versions disappear, and real breaking changes come first", () => {
  const fixed = "## Fixed\n\n- Model links work.";
  const notes = releaseNotes(
    fixed +
      "\n\n## Added\n\n## Breaking changes\n\n- Change the field.\n\n## Removed\n\n- None.",
  );
  assert.deepEqual(
    notes
      .filter((node) => node.type === "heading")
      .map((node) => node.children[0].value),
    ["Breaking changes", "Fixed"],
  );
  assert.deepEqual(
    releaseNotes(fixed + "\n\n## Changed\n\nN/A"),
    releaseNotes(fixed),
  );
  assert.deepEqual(
    releaseNotes("## Breaking changes\n\nNone.\n\n" + fixed).map(
      (node) => node.type,
    ),
    ["heading", "list"],
  );
  for (const body of [
    null,
    "",
    "## Fixed",
    "## Added\n- ",
    "## Breaking changes\n\nNone.",
    "## Breaking changes\n\nNo breaking changes.",
  ]) {
    assert.deepEqual(releaseNotes(body), []);
    const doc = { children: [] };
    changelog({ releases: [{ tag: "v1.0.0", date: "2024-02-01", body }] })(
      doc,
      { path: "/documentation/changelog.mdx" },
    );
    assert.equal(doc.children.length, 0);
  }
});

test("notes support only public sections and safe Markdown", () => {
  const valid = "## Breaking changes\n\n- Rename `old` to `current`.\n";
  assert.equal(
    releaseNotes(valid)[1].children[0].children[0].children[1].type,
    "inlineCode",
  );
  assert.doesNotThrow(() =>
    releaseNotes("## Added\n\n- See [the docs](https://example.com/)."),
  );
  for (const body of [
    "Untagged internal summary",
    "## Unreleased\n\n- Future",
    valid + "\n## Internal\n\n- CI",
    valid + "\n## Unreleased\n\n- Future",
    valid + valid,
    valid + "\n## Fixed\n\n- <script>alert(1)</script>",
    valid + "\n## Fixed\n\n- [Open](javascript:alert)",
    valid + "\n## Fixed\n\n- ![image](https://other.invalid)",
  ]) {
    assert.throws(() => releaseNotes(body), /release notes/i);
  }
});
