const { load } = require("cheerio");
const { test, expect } = require("./coverage.cjs");
const contract = require("../../frontend/openapi.json");
const base = "https://docs.wardnai.dev/models/";

test("docs initialize their own tag manager just once on client navigation", async ({
  page,
}) => {
  const requests = [];
  page.on("request", (request) => {
    if (request.url().startsWith("https://www.googletagmanager.com/"))
      requests.push(request.url());
  });
  await page.goto("./");
  await expect(
    page.locator('script[src*="googletagmanager.com"]'),
  ).toHaveJSProperty("async", true);
  await page
    .locator("nav.navbar")
    .getByRole("link", { name: "API Reference", exact: true })
    .click();
  await expect(page).toHaveURL(/\/models\/api-reference\/$/);
  expect(requests).toEqual([
    "https://www.googletagmanager.com/gtm.js?id=GTM-DOCSTEST",
  ]);
  expect(
    await page.evaluate(() =>
      window.dataLayer.map((entry) => [entry[0], entry[1] instanceof Date]),
    ),
  ).toEqual([["js", true]]);
});

test("the documentation share image is mounted under the docs prefix and works without JavaScript", async ({
  request,
}) => {
  const image = await request.get("./docs-card.png");
  expect(image.headers()["content-type"]).toMatch(/^image\/png/);
  const bytes = await image.body();
  expect([bytes.readUInt32BE(16), bytes.readUInt32BE(20)]).toEqual([1200, 630]);
  for (const path of [
    "./",
    "./sources/",
    "./api-reference/models/get-model/",
  ]) {
    const $ = load(await (await request.get(path)).text());
    expect($('meta[property="og:image"]').attr("content")).toBe(
      base + "docs-card.png",
    );
    expect($('meta[name="twitter:image"]').attr("content")).toBe(
      base + "docs-card.png",
    );
    expect($('meta[name="twitter:card"]').attr("content")).toBe(
      "summary_large_image",
    );
    expect($('meta[property="og:image:alt"]').attr("content")).toContain(
      "AI Model Catalog",
    );
  }
});

test("the changelog publishes release notes and migration steps in HTML, search and Markdown", async ({
  request,
}) => {
  const $ = load(await (await request.get("./changelog/")).text());
  const article = $("article .theme-doc-markdown");
  expect($(".release-draft")).toHaveLength(0);
  expect(article.text()).not.toMatch(/Draft|Local preview/);
  article.find(".hash-link").remove();
  const versions = article.find("h2");
  expect(versions.map((_, el) => $(el).text()).get()).toEqual([
    "v1.2.0 · 2024-04-03",
    "v0.0.1 · 2024-04-02",
  ]);
  expect(versions.first().find("a").attr("href")).toBe(
    "https://github.com/abhi1693/ai-model-catalog/releases/tag/v1.2.0",
  );
  expect(versions.first().next("h3").text()).toBe("Breaking changes");
  expect(versions.first().next().next().find("code").first().text()).toBe(
    "new_field",
  );
  expect(versions.last().next("h3").text()).toBe("Find and compare models");
  expect(
    versions
      .last()
      .nextAll("h3")
      .map((_, el) => $(el).text())
      .get(),
  ).not.toContain("Breaking changes");
  expect(article.text()).toContain("Compare up to five listings");
  expect(article.text()).not.toContain("None.");
  for (const path of [
    "./changelog/index.md",
    "./search-index.json",
    "./llms-full.txt",
  ]) {
    const text = await (await request.get(path)).text();
    expect(text).toContain("Keep model selections");
    expect(text).not.toMatch(/Hidden draft|v1\.3\.0/);
  }
});

test("every page is navigable, canonical and available in HTML and Markdown", async ({
  request,
}) => {
  const sitemap = await (await request.get("./sitemap.xml")).text();
  const pages = load(sitemap, { xml: true })("loc")
    .toArray()
    .map((loc) => loc.children[0].data);
  const index = await (await request.get("./llms.txt")).text();
  expect(index.match(/^## .+$/gm)).toEqual([
    "## Resources",
    "## Guides",
    "## API reference",
  ]);
  expect(index.match(/^### .+$/gm)?.sort()).toEqual([
    "### Deprecations",
    "### Downloads",
    "### Models",
    "### Providers",
  ]);
  const full = await (await request.get("./llms-full.txt")).text();
  const reached = new Set();
  for (const page of pages) {
    expect(page.startsWith(base)).toBeTruthy();
    const relative = "./" + page.slice(base.length);
    const html = await request.get(relative);
    expect(html.ok(), relative).toBe(true);
    const $ = load(await html.text());
    const title = $("article h1").text();
    expect(title).not.toBe("");
    expect($("link[rel=canonical]").attr("href")).toBe(page);
    expect($('link[rel=alternate][type="text/markdown"]').attr("href")).toBe(
      new URL(page).pathname + "index.md",
    );
    $("aside a[href], nav.navbar a[href]").each((_, link) => {
      reached.add(new URL($(link).attr("href"), page).href);
    });
    expect(index).toContain(page + "index.md");
    const md = await (await request.get(relative + "index.md")).text();
    expect(md).toContain("# " + title);
    expect(full).toContain(md.trim());
  }
  expect(pages).toContain(base + "freshness/");
  expect(pages).toContain(base + "changelog/");
  for (const page of pages) expect(reached.has(page), page).toBeTruthy();
  expect(await (await request.get("./openapi.json")).json()).toEqual(contract);
  expect(await (await request.get("./robots.txt")).text()).toContain(
    "Sitemap: " + base + "sitemap.xml",
  );
  const discovery = await (await request.get("./ai-catalog.json")).json();
  expect(discovery.entries[0].url).toBe(base + "openapi.json");
  const search = await (await request.get("./search-index.json")).text();
  expect(search).toContain("How often does the catalog sync?");
  expect(search).toContain("Changelog");
  expect(search + index + full).not.toMatch(
    /artifacts\/engineering|ai-gateway\/getting-started|GATEWAY_URL/,
  );
  expect(full).toContain("models[].prices.input");
});
