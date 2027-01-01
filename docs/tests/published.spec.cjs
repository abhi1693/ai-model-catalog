const { load } = require("cheerio");
const { test, expect } = require("./coverage.cjs");
const contract = require("../../frontend/openapi.json");
const base = "https://docs.wardnai.dev/models/";

test("docs wait for consent, initialize their own tag manager once and honor withdrawal", async ({
  page,
}) => {
  const requests = [];
  const errors = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("request", (request) => {
    if (request.url().startsWith("https://www.googletagmanager.com/"))
      requests.push(request.url());
  });
  await page.goto("./");
  const prompt = page.getByRole("region", { name: "Analytics cookies" });
  const settings = page
    .getByRole("contentinfo")
    .getByRole("button", { name: "Cookie settings" });
  await expect(prompt).toBeVisible();
  expect(errors).toEqual([]);
  expect(requests).toEqual([]);
  expect(await page.evaluate(() => "dataLayer" in window)).toBe(false);
  await prompt
    .getByRole("button", { name: "Decline analytics" })
    .press("Enter");
  await page.reload();
  await settings.press("Enter");
  expect(requests).toEqual([]);
  await prompt.getByRole("button", { name: "Allow analytics" }).press("Enter");
  await expect(settings).toBeFocused();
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
  await settings.click();
  await Promise.all([
    page.waitForEvent("load"),
    prompt.getByRole("button", { name: "Decline analytics" }).click(),
  ]);
  await expect(settings).toBeEnabled();
  await expect(prompt).toHaveCount(0);
  expect(requests).toHaveLength(1);
  expect(await page.evaluate(() => "dataLayer" in window)).toBe(false);
});

test("the API footer leads to the hosted terms, contact and privacy choices", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("./api-reference/");
  const footer = page.getByRole("contentinfo");
  await expect(footer).toContainText("WardnAI");
  for (const name of ["Resources", "Legal", "Contact"]) {
    await expect(
      footer.getByRole("heading", { name, exact: true }),
    ).toBeVisible();
  }
  await expect(
    footer.getByRole("link", { name: "API Reference" }),
  ).toHaveAttribute("href", "/models/api-reference/");
  await expect(
    footer.getByRole("link", { name: "desk.abhimanyu@gmail.com" }),
  ).toHaveAttribute("href", "mailto:desk.abhimanyu@gmail.com");
  const terms = footer.getByRole("link", { name: "Terms and Conditions" });
  await expect(terms).toHaveAttribute("href", "/models/legal/terms/");
  await expect(
    footer.getByRole("link", { name: "Privacy Policy" }),
  ).toHaveAttribute("href", "/models/legal/privacy/");
  await expect(
    footer.getByRole("link", { name: "Cookie Policy" }),
  ).toHaveAttribute("href", "/models/legal/cookies/");
  await expect(
    page.getByRole("region", { name: "Analytics cookies" }),
  ).toBeVisible();
  await page.keyboard.press("End");
  await terms.click();
  const article = page.getByRole("article");
  await expect(article.getByRole("heading", { level: 1 })).toHaveText(
    "Terms and Conditions",
  );
  await expect(
    article.getByRole("link", { name: "desk.abhimanyu@gmail.com" }).first(),
  ).toHaveAttribute("href", "mailto:desk.abhimanyu@gmail.com");
  await expect(article).toContainText(/permanent ban/i);
  await expect(article).toContainText("WardnAI");
  await expect(article).toContainText("WebMCP");
  await expect(
    article.getByRole("link", { name: "MIT license" }),
  ).toHaveAttribute(
    "href",
    "https://github.com/abhi1693/ai-model-catalog/blob/master/LICENSE",
  );
  for (const [path, section] of [
    ["./", "#commercial-access"],
    ["./gateway/", "#commercial-access"],
    ["./agents/", ""],
    ["./api-reference/", ""],
  ]) {
    const $ = load(await (await request.get(path)).text());
    expect(
      $(`article a[href="/models/legal/terms/${section}"]`).length,
      path,
    ).toBeGreaterThan(0);
  }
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

test("documentation links to an ARD manifest under the configured mount", async ({
  page,
  request,
}) => {
  await page.goto("./");
  await expect(page.locator('link[rel="ard"]')).toHaveAttribute(
    "href",
    "/models/ard.json",
  );
  const manifest = await (await request.get("./ard.json")).json();
  expect(manifest).toEqual(
    await (await request.get("./ai-catalog.json")).json(),
  );
  expect(manifest.entries[0]).toMatchObject({
    displayName: "AI Model Catalog API",
    type: "application/vnd.oai.openapi+json",
  });
});

test("docs use the site icon for browsers that probe the origin favicon", async ({
  request,
}) => {
  const icon = await request.get("/favicon.ico");
  expect(icon.ok()).toBe(true);
  expect(icon.headers()["content-type"]).toContain("image/");
  expect(await icon.body()).toEqual(
    await (await request.get("./wardn-ai.svg")).body(),
  );
});

test("the docs consent notice paints before scripts and never flashes after a saved choice", async ({
  page,
}) => {
  const errors = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  let ready = Promise.withResolvers();
  await page.route("**/assets/js/*.js*", async (route) => {
    await ready.promise;
    await route.continue();
  });
  const heading = page.getByText("Allow analytics cookies?", { exact: true });
  try {
    await page.goto("./api-reference/models/browse-catalog/", {
      waitUntil: "commit",
    });
    await expect(heading).toBeVisible();
    expect(await page.evaluate(() => "dataLayer" in window)).toBe(false);
  } finally {
    ready.resolve();
  }
  await page.getByRole("button", { name: "Decline analytics" }).click();
  ready = Promise.withResolvers();
  try {
    await page.reload({ waitUntil: "commit" });
    await expect(page.getByRole("contentinfo")).toBeVisible();
    await expect(heading).toBeHidden();
  } finally {
    ready.resolve();
  }
  await expect(
    page.getByRole("button", { name: "Cookie settings" }),
  ).toBeEnabled();
  await expect(heading).toHaveCount(0);
  expect(errors).toEqual([]);
});
test.describe("non-scripted guides", () => {
  test.use({ javaScriptEnabled: false });
  test("reading the cookie policy does not expose a non-functional consent prompt", async ({
    page,
  }) => {
    await page.goto("./legal/cookies/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(
      page.getByText("Allow analytics cookies?", { exact: true }),
    ).toBeHidden();
    await expect(
      page.locator('script[src*="googletagmanager.com"]'),
    ).toHaveCount(0);
  });
});
