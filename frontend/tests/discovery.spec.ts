import { apiOrigin } from "./api";
import { expect, test } from "@playwright/test";
import { getGetModelUrl, getSearchModelsUrl } from "../src/api/catalog";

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
  const jsonld = JSON.parse(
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
  await expect(page.locator('meta[property="og:title"]')).toHaveAttribute(
    "content",
    /Inkling 2 Small/,
  );
  expect((await page.goto("/models/cerebras/no-such-model"))?.status()).toBe(
    404,
  );
  await page.close();
});

test("machine-readable discovery and real Markdown resolve at the public origin", async ({
  request,
}) => {
  for (const [path, snippet] of [
    ["/robots.txt", "/sitemap.xml"],
    ["/sitemap.xml", "/models/cerebras/inkling-2-small"],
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
  expect(await card.json()).toMatchObject({
    name: "io.github.abhi1693/ai-model-catalog",
    remotes: [{ type: "streamable-http", url: apiOrigin + "/mcp" }],
  });
  const text = await (await request.get("/llms.txt")).text();
  expect(text).toContain(apiOrigin + "/v1/catalog.json");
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
  const result = await response.json();
  expect(result.result.tools.map((t: { name: string }) => t.name)).toContain(
    "get_model",
  );
});
