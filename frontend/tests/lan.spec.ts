import { expect, test } from "./fixtures";

import { apiOrigin } from "./api";
import { getBrowseCatalogUrl, getGetCatalogUrl } from "../src/api/catalog";

const requestBody = { jsonrpc: "2.0", id: 1, method: "tools/list" };
const accept = "application/json, text/event-stream";

test("the app and agent index link directly to the documentation on the LAN", async ({
  page,
  request,
  baseURL,
}) => {
  const docs = new URL("/models/", baseURL);
  docs.port = "3100";
  for (const path of ["/", "/models/cerebras/inkling-2-small"]) {
    await page.goto(path);
    const link = page.getByRole("link", { name: "Catalog docs", exact: true });
    await expect(link).toHaveAttribute("href", docs.href);
    for (const name of ["Catalog docs", "Catalog JSON", "GitHub"]) {
      const action = page
        .locator("header")
        .getByRole("link", { name, exact: true });
      await expect(action).toHaveAttribute("target", "_blank");
      await expect(action).toHaveAttribute("rel", /noopener|noreferrer/);
    }
    await expect(page.locator('link[rel="help"]')).toHaveAttribute(
      "href",
      docs.href,
    );
    for (const width of [320, 390, 768, 850, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      await expect(link).toBeInViewport();
      expect(
        await page
          .locator("header .wrap")
          .evaluate((el) => el.scrollWidth <= el.clientWidth),
      ).toBe(true);
    }
  }
  const guide = await request.get("/llms.txt", {
    headers: { host: "192.168.42.16:3000" },
  });
  expect(await guide.text()).toContain(
    "http://192.168.42.16:3100/models/llms.txt",
  );
});

test("model pages negotiate Markdown without changing normal and RSC navigation", async ({
  request,
}) => {
  const path = "/models/cerebras/inkling-2-small";
  for (const [accept, format] of [
    ["text/html", "text/html"],
    ["text/html, text/markdown;q=0.00", "text/html"],
    ["text/markdown-extra", "text/html"],
    ["application/json, text/markdown; q=0.7", "text/markdown"],
    ["Text/Markdown", "text/markdown"],
  ]) {
    const response = await request.get(path, { headers: { accept } });
    expect(response.status(), accept).toBe(200);
    expect(response.headers()["content-type"], accept).toContain(format);
    // Normal loads must revalidate. Markdown varies by representation.
    if (format === "text/html") {
      expect(response.headers()["cache-control"]).toContain("private");
      expect(response.headers()["cache-control"]).toContain("no-cache");
    } else expect(response.headers().vary?.split(/,\s*/i)).toContain("Accept");
  }
  const rsc = await request.get(path, {
    headers: { rsc: "1", accept: "text/markdown" },
  });
  expect(rsc.headers()["content-type"]).toContain("text/x-component");
});

test("Markdown and its canonical link keep the requested LAN origin", async ({
  request,
}) => {
  const path = "/models/cerebras/inkling-2-small";
  const host = "192.168.42.16:3000";
  for (const suffix of [".md", ""]) {
    const response = await request.get(path + suffix, {
      headers: { host, accept: suffix ? "*/*" : "text/markdown" },
    });
    expect(response.headers().link).toContain(
      `<http://${host}${path}>; rel="canonical"`,
    );
    expect(await response.text()).toContain(
      "http://192.168.42.16:8100/v1/model?",
    );
  }
});

test("discovery and direct MCP follow the current private IPv4 address", async ({
  request,
}) => {
  for (const address of [
    "192.168.42.16",
    "10.1.2.3",
    "172.16.2.1",
    "172.31.255.10",
  ]) {
    const host = address + ":3000";
    const origin = "http://" + host;
    const card = await request.get("/mcp/server-card", { headers: { host } });
    expect(await card.json()).toHaveProperty(
      "remotes.0.url",
      "http://" + address + ":8100/mcp",
    );
    const response = await request.post(apiOrigin + "/mcp", {
      headers: { host: host.replace(":3000", ":8100"), origin, accept },
      data: requestBody,
    });
    expect(response.status(), origin).toBe(200);
    expect(await response.json()).toHaveProperty(
      "result.tools",
      expect.arrayContaining([
        expect.objectContaining({ name: "search_models" }),
      ]),
    );
  }
});

test("an unrelated browser origin cannot use LAN MCP", async ({ request }) => {
  const host = "192.168.42.16:3000";
  for (const origin of [
    "http://192.168.42.17:3000",
    "http://192.168.42.16:3001",
    "https://192.168.42.16:3000",
    "http://localhost:3000",
    "null",
    "https://unrelated.example",
  ]) {
    const response = await request.post(apiOrigin + "/mcp", {
      headers: { host: host.replace(":3000", ":8100"), origin, accept },
      data: requestBody,
    });
    expect(response.status(), origin).toBe(403);
  }
});

test("only literal private addresses can supply LAN links or a browser origin", async ({
  request,
}) => {
  for (const host of [
    "192.168.fake.example:3000",
    "192.168.42.16.example:3000",
    "10.0.0.300:3000",
    "172.15.0.1:3000",
    "172.32.0.1:3000",
    "192.0.2.8:3000",
    "169.254.169.254:3000",
    "0.0.0.0:3000",
  ]) {
    const origin = "http://" + host;
    const card = await request.get("/mcp/server-card", { headers: { host } });
    expect(await card.json()).toHaveProperty(
      "remotes.0.url",
      "http://localhost:8100/mcp",
    );
    const response = await request.post(apiOrigin + "/mcp", {
      headers: { host: host.replace(":3000", ":8100"), origin, accept },
      data: requestBody,
    });
    expect(response.status(), host).toBe(403);
  }
});

test("the same development asset loads after a LAN address change", async ({
  request,
}) => {
  const html = await (await request.get("/")).text();
  const asset = html.match(
    /<script[^>]* src="(\/_next\/static\/[^"]+\.js[^"]*)"/,
  )?.[1];
  expect(asset).toBeTruthy();
  for (const host of ["10.0.1.23:3000", "192.168.42.16:3000"]) {
    const response = await request.get(asset!, {
      headers: { host, origin: "http://" + host },
    });
    expect(response.status(), host).toBe(200);
    expect(response.headers()["content-type"]).toContain("javascript");
  }
});

test("the browser calls FastAPI directly and Next does not relay backend routes", async ({
  page,
  request,
}) => {
  const response = page.waitForResponse((r) =>
    r.url().endsWith(getBrowseCatalogUrl()),
  );
  await page.goto("/");
  const initial = await response;
  expect(initial.url()).toBe(apiOrigin + getBrowseCatalogUrl());
  expect(initial.status()).toBe(200);
  await expect(
    page.getByRole("link", { name: "Catalog JSON" }),
  ).toHaveAttribute("href", apiOrigin + getGetCatalogUrl());
  for (const url of [getBrowseCatalogUrl(), "/openapi.json", "/mcp"]) {
    const result = await request.get(url);
    expect(result.status(), url).toBe(404);
  }
  const text = await (await request.get("/llms.txt")).text();
  expect(text).toContain(apiOrigin + "/openapi.json");
  expect(text).toContain(apiOrigin + "/mcp)");
  const markdown = await (
    await request.get("/models/cerebras/inkling-2-small.md")
  ).text();
  expect(markdown).toContain(apiOrigin + "/v1/model?");
});

test("local links use the incoming HTTPS scheme and reject invalid protocols", async ({
  request,
}) => {
  const host = "172.16.0.23:3000";
  for (const [value, expected] of [
    ["https", "https"],
    ["file", "http"],
  ]) {
    const guide = await request.get("/llms.txt", {
      headers: { host, "x-forwarded-proto": value },
    });
    expect(await guide.text()).toContain(
      expected + "://172.16.0.23:3100/models/llms.txt",
    );
  }
});
