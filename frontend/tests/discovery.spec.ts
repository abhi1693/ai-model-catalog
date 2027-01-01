import { apiOrigin } from "./api";
import { expect, test } from "./fixtures";
import { getGetModelUrl, getSearchModelsUrl } from "../src/api/catalog";

for (const [id, title] of [
  ["test/model:batch", "Router Batch"],
  ["test/model%3Abatch", "Router Literal Percent"],
]) {
  test(
    "model links preserve the exact namespaced ID " + id,
    async ({ page, request, baseURL }) => {
      const path =
        "/models/openrouter/" + id.split("/").map(encodeURIComponent).join("/");
      const response = await page.goto(path);
      expect(response?.status()).toBe(200);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
      await expect(
        page.getByRole("button", { name: "Copy model ID" }),
      ).toContainText(id);
      await expect(page.locator('link[rel="canonical"]')).toHaveAttribute(
        "href",
        baseURL + path,
      );
      await expect(page.locator('meta[property="og:url"]')).toHaveAttribute(
        "content",
        baseURL + path,
      );
      await expect(page.locator('link[type="text/markdown"]')).toHaveAttribute(
        "href",
        baseURL + path + ".md",
      );
      await expect(
        page.getByRole("link", { name: "JSON", exact: true }),
      ).toHaveAttribute(
        "href",
        apiOrigin + getGetModelUrl({ provider: "openrouter", upstream_id: id }),
      );
      const markdown = await request.get(path + ".md");
      expect(markdown.status()).toBe(200);
      expect(markdown.headers().link).toBe(
        "<" + baseURL + path + '>; rel="canonical"',
      );
      expect(await markdown.text()).toContain(title);
    },
  );
}

test("social crawlers get the catalog card on list, provider and model pages", async ({
  request,
  baseURL,
}) => {
  const image = new URL("/catalog-card.png", baseURL).href;
  const card = await request.get(image);
  expect(card.status()).toBe(200);
  expect(card.headers()["content-type"]).toBe("image/png");
  const bytes = await card.body();
  expect([bytes.readUInt32BE(16), bytes.readUInt32BE(20)]).toEqual([1200, 630]);
  for (const path of [
    "/",
    "/providers",
    "/providers/cerebras",
    "/deprecations",
    "/models/cerebras/inkling-2-small",
  ]) {
    const html = await (
      await request.get(path, { headers: { "user-agent": "Twitterbot" } })
    ).text();
    const head = html.split("</head>")[0];
    expect(head).toContain('property="og:image" content="' + image + '"');
    expect(head).toContain('property="og:image:width" content="1200"');
    expect(head).toContain('property="og:image:height" content="630"');
    expect(head).toContain('name="twitter:card" content="summary_large_image"');
    expect(head).toContain('name="twitter:image" content="' + image + '"');
  }
});

test("crawlers can discover useful HTML, model facts and provider pages without JavaScript", async ({
  browser,
  baseURL,
}) => {
  const page = await browser.newPage({ baseURL, javaScriptEnabled: false });
  await page.goto("/");
  await expect(page.locator('link[rel="service-desc"]')).toHaveAttribute(
    "href",
    apiOrigin + "/openapi.json",
  );
  await expect(
    page.getByRole("heading", { name: "Models", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Inkling 2 Small", { exact: true }).first(),
  ).toBeVisible();
  const jsonld: unknown = JSON.parse(
    (await page
      .locator("script[type='application/ld+json']")
      .first()
      .textContent())!,
  );
  expect(jsonld).toMatchObject({
    "@type": "Dataset",
    distribution: { contentUrl: apiOrigin + "/v1/catalog.json" },
  });
  await page.goto("/providers/cerebras");
  await expect(
    page.locator('a[href="/models/cerebras/inkling-2-small"]').first(),
  ).toBeVisible();
  await page
    .locator('a[href="/models/cerebras/inkling-2-small"]')
    .first()
    .click();
  await expect(page).toHaveTitle(/Inkling 2 Small.*Cerebras/);
  await expect(
    page.getByRole("heading", { name: "Inkling 2 Small", exact: true }),
  ).toBeVisible();
  await expect(page.locator("body")).toContainText("$0.19");
  await expect(
    page.getByRole("link", { name: "JSON", exact: true }),
  ).toHaveAttribute(
    "href",
    apiOrigin +
      getGetModelUrl({ provider: "cerebras", upstream_id: "inkling-2-small" }),
  );
  await expect(page.locator("link[rel=canonical]")).toHaveAttribute(
    "href",
    baseURL + "/models/cerebras/inkling-2-small",
  );
  const modelPage: unknown = JSON.parse(
    (await page.locator('script[type="application/ld+json"]').textContent())!,
  );
  expect(modelPage).toMatchObject({
    "@type": "WebPage",
    url: baseURL + "/models/cerebras/inkling-2-small",
    mainEntity: {
      identifier: "inkling-2-small",
      provider: { name: "Cerebras" },
    },
    breadcrumb: {
      "@type": "BreadcrumbList",
      itemListElement: [
        { position: 1, item: baseURL + "/" },
        { position: 2, item: baseURL + "/providers/cerebras" },
        { position: 3, name: "Inkling 2 Small" },
      ],
    },
  });
  await expect(page.locator('meta[property="og:title"]')).toHaveAttribute(
    "content",
    /Inkling 2 Small/,
  );
  expect((await page.goto("/models/cerebras/no-such-model"))?.status()).toBe(
    404,
  );
  await page.close();
});

test.describe("server-rendered discovery", () => {
  test.use({ javaScriptEnabled: false });
  test("the footer groups resources, legal pages and contact without scripts", async ({
    page,
    baseURL,
  }) => {
    await page.goto("/models/cerebras/inkling-2-small");
    const docs = await page
      .getByRole("link", { name: "Catalog docs" })
      .getAttribute("href");
    const footer = page.getByRole("contentinfo");
    await expect(footer).toContainText("WardnAI");
    await expect(footer.getByRole("link", { name: "GitHub" })).toHaveText(
      "GitHub",
    );
    await expect(footer.getByRole("link", { name: "GitHub" })).toHaveAttribute(
      "target",
      "_blank",
    );
    await expect(
      page.getByRole("link", { name: "JSON", exact: true }),
    ).toHaveAttribute("target", "_blank");
    for (const name of ["Resources", "Legal", "Contact"]) {
      await expect(
        footer.getByRole("heading", { name, exact: true }),
      ).toBeVisible();
    }
    for (const [name, path] of [
      ["Quick Start", ""],
      ["API Reference", "api-reference/"],
      ["Agents and MCP", "agents/"],
    ]) {
      await expect(footer.getByRole("link", { name })).toHaveAttribute(
        "href",
        docs + path,
      );
      await expect(footer.getByRole("link", { name })).toHaveAttribute(
        "target",
        "_blank",
      );
    }
    await expect(
      footer.getByRole("link", { name: "desk.abhimanyu@gmail.com" }),
    ).toHaveAttribute("href", "mailto:desk.abhimanyu@gmail.com");
    await expect(
      footer.getByRole("link", { name: "desk.abhimanyu@gmail.com" }),
    ).toHaveText("desk.abhimanyu@gmail.com");
    for (const [name, path, detail] of [
      ["Terms and Conditions", "/legal/terms", "permanent ban"],
      ["Privacy Policy", "/legal/privacy", "IP address"],
      ["Cookie Policy", "/legal/cookies", "Cookie settings"],
    ]) {
      const link = footer.getByRole("link", { name });
      await expect(link).toHaveAttribute("href", path);
      await link.press("Enter");
      await expect(page).toHaveURL(baseURL + path);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(name);
      const main = await page.getByRole("main").boundingBox();
      const article = await page.getByRole("article").boundingBox();
      expect(article?.x).toBe(main?.x);
      expect(article?.width).toBe(main?.width);
      await expect(page.getByRole("article")).toContainText(detail);
      await expect(page.getByRole("article")).toContainText("WardnAI");
      await expect(page.locator('link[rel="canonical"]')).toHaveAttribute(
        "href",
        baseURL + path,
      );
    }
    expect((await page.goto("/legal/unknown"))?.status()).toBe(404);
  });
  for (const path of ["/providers", "/providers/cerebras", "/deprecations"]) {
    test(
      path + " describes the same entries as its visible links",
      async ({ page, baseURL }) => {
        await page.goto(path);
        const selector = path === "/providers" ? "/providers/" : "/models/";
        const links = await page
          .locator('main a[href^="' + selector + '"]')
          .evaluateAll((anchors) =>
            anchors.map(
              (a) =>
                new URL(a.getAttribute("href") ?? "", document.baseURI).href,
            ),
          );
        expect(links.length).toBeGreaterThan(0);
        const script = page.locator('script[type="application/ld+json"]');
        await expect(script).toHaveCount(1);
        expect(JSON.parse((await script.textContent())!)).toMatchObject({
          "@context": "https://schema.org",
          "@type": "CollectionPage",
          url: baseURL + path,
          mainEntity: {
            "@type": "ItemList",
            itemListElement: links.map((href, index) => ({
              "@type": "ListItem",
              position: index + 1,
              url: href,
              name: expect.any(String),
            })),
          },
        });
      },
    );
  }
});

test("robots and the agent index point to the public sitemap with unique canonical URLs", async ({
  request,
  page,
  baseURL,
}) => {
  const sitemap = baseURL + "/sitemap.xml";
  const robots = await (await request.get("/robots.txt")).text();
  expect(robots).toMatch(/User-Agent: \*\s+Allow: \/\s/);
  expect(robots).toContain("Sitemap: " + sitemap);
  const xml = await request.get("/sitemap.xml");
  expect(xml.headers()["content-type"]).toContain("application/xml");
  const urls = await page.evaluate(
    (text) => {
      const document = new DOMParser().parseFromString(text, "application/xml");
      if (document.getElementsByTagName("parsererror").length)
        throw new Error("Invalid sitemap XML");
      return Array.from(
        document.getElementsByTagName("url"),
        (node) => node.getElementsByTagName("loc").item(0)?.textContent,
      );
    },
    await xml.text(),
  );
  expect(new Set(urls).size).toBe(urls.length);
  expect(urls.every((url) => url?.startsWith(baseURL + "/"))).toBe(true);
  for (const path of [
    "/",
    "/providers",
    "/deprecations",
    "/legal/terms",
    "/legal/privacy",
    "/legal/cookies",
    "/providers/cerebras",
    "/models/cerebras/inkling-2-small",
  ]) {
    expect(urls).toContain(baseURL + path);
  }
  expect(await (await request.get("/llms.txt")).text()).toContain(sitemap);
});

test("machine-readable discovery and real Markdown resolve at the public origin", async ({
  request,
}) => {
  for (const [path, snippet] of [
    ["/llms.txt", "/mcp"],
    ["/llms-full.txt", "inkling-2-small"],
    ["/openapi.json", "/v1/model"],
    ["/v1/schema.json", "Offering"],
    ["/.well-known/ai-catalog.json", "/mcp/server-card"],
    ["/mcp/server-card", "streamable-http"],
    ["/models/cerebras/inkling-2-small.md", "inkling-2-small"],
    [
      getGetModelUrl({ provider: "cerebras", upstream_id: "inkling-2-small" }),
      "price_source",
    ],
    [
      getSearchModelsUrl({
        capability: ["tools", "vision"],
        provider: "cerebras",
      }),
      "inkling-2-small",
    ],
  ]) {
    const response = await request.get(
      path.startsWith("/v1/") || path === "/openapi.json"
        ? apiOrigin + path
        : path,
    );
    expect(response.status(), path).toBe(200);
    expect(await response.text(), path).toContain(snippet);
  }
  const card = await request.get("/mcp/server-card");
  expect(card.headers()["content-type"]).toContain(
    "application/mcp-server-card+json",
  );
  const serverCard: unknown = await card.json();
  expect(serverCard).toMatchObject({
    name: "io.github.abhi1693/ai-model-catalog",
    description: expect.stringMatching(/^.{1,100}$/),
    remotes: [{ type: "streamable-http", url: apiOrigin + "/mcp" }],
  });
  expect(serverCard).toMatchObject({
    description: expect.stringMatching(
      /commercial.*https:\/\/models\.wardnai\.dev\/legal\/terms/,
    ),
  });
  const text = await (await request.get("/llms.txt")).text();
  expect(text).toContain(apiOrigin + "/v1/catalog.json");
  expect(text).toContain("/legal/terms");
  expect(text).toContain("desk.abhimanyu@gmail.com");
  expect(text).not.toContain("http://backend:");
  const markdown = await request.get("/models/cerebras/inkling-2-small", {
    headers: { Accept: "text/markdown" },
  });
  expect(markdown.headers()["content-type"]).toContain("text/markdown");
  expect(await markdown.text()).toContain("Cerebras");
});

test("read-only MCP discovery reaches FastAPI directly", async ({
  request,
}) => {
  const response = await request.post(apiOrigin + "/mcp", {
    headers: { Accept: "application/json, text/event-stream" },
    data: { jsonrpc: "2.0", method: "tools/list", id: 1 },
  });
  expect(response.status()).toBe(200);
  expect(await response.json()).toHaveProperty(
    "result.tools",
    expect.arrayContaining([expect.objectContaining({ name: "get_model" })]),
  );
});

test("HTML points to the named ARD entry, a reachable card and the direct API connection", async ({
  request,
  page,
  baseURL,
}) => {
  const response = await page.goto("/changes");
  expect(response?.headers().link).toContain(
    '</.well-known/ard.json>; rel="ard"',
  );
  await expect(page.locator('link[rel="ard"]')).toHaveAttribute(
    "href",
    "/.well-known/ard.json",
  );
  const preconnect = page.locator('link[rel="preconnect"]');
  await expect(preconnect).toHaveAttribute("href", apiOrigin);
  await expect(preconnect).toHaveAttribute("crossorigin", /^(anonymous)?$/);
  const manifest = await request.get("/.well-known/ard.json");
  expect(manifest.status()).toBe(200);
  const data: unknown = await manifest.json();
  expect(data).toMatchObject({
    entries: [
      {
        identifier:
          "urn:air:" + new URL(baseURL!).hostname + ":mcp:ai-model-catalog",
        displayName: "AI Model Catalog",
        type: "application/mcp-server-card+json",
        url: baseURL + "/mcp/server-card",
      },
    ],
  });
  expect(
    await (await request.get("/.well-known/ai-catalog.json")).json(),
  ).toEqual(data);
  expect((await request.get("/mcp/server-card")).status()).toBe(200);
});

test("Changes HTML can be restored from history and revalidates privately", async ({
  request,
}) => {
  const html = await request.get("/changes?kind=price");
  expect(html.status()).toBe(200);
  const cache = html.headers()["cache-control"];
  expect(cache).toContain("private");
  expect(cache).toContain("no-cache");
  expect(cache).not.toContain("no-store");
});
