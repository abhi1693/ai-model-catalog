import { expect, test } from "./fixtures";
import {
  type Error as CatalogError,
  getSearchModelsUrl,
} from "../src/api/catalog";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    type Register = NonNullable<Document["modelContext"]>["registerTool"];
    type Tool = Parameters<Register>[0];
    type Input = Parameters<Tool["execute"]>[0];
    const tools = new Map<
      string,
      Omit<Tool, "execute"> & { execute(params: Input): Promise<unknown> }
    >();
    const run = (name: string, params: Input) => {
      const tool = tools.get(name);
      if (!tool) throw new Error("Missing tool " + name);
      return tool.execute(params);
    };
    Object.defineProperty(document, "modelContext", {
      configurable: true,
      value: {
        registerTool(tool: Tool, options: Parameters<Register>[1]) {
          if (tools.has(tool.name)) throw new Error("duplicate WebMCP tool");
          tools.set(tool.name, tool);
          options.signal.addEventListener(
            "abort",
            () => tools.delete(tool.name),
            { once: true },
          );
          document.documentElement.dataset.toolNames = Array.from(tools.keys())
            .sort((a, b) => a.localeCompare(b))
            .join(",");
        },
      },
    });
    document.addEventListener("lookup-once", async () => {
      try {
        await run("search_models", { q: "inkling" });
      } catch (error) {
        if (error instanceof Error)
          document.documentElement.dataset.toolError = error.message;
      }
    });
    document.addEventListener("run-lookup", async () => {
      const key = { provider: "cerebras", upstream_id: "inkling-2-small" };
      const matches = await run("search_models", {
        provider: "cerebras",
        capability: ["tools", "vision"],
      });
      const found = await run("get_model", key);
      const notices = await run("find_replacements", {
        provider: "openai",
        upstream_id: "gpt-image-2",
      });
      const compared = await run("compare_models", {
        ids: [
          "cerebras/inkling-2-small",
          "fireworks/accounts/fireworks/models/glm-5p3",
        ],
      });
      document.documentElement.dataset.toolResult = JSON.stringify({
        safe: Array.from(tools.values()).every(
          (t) =>
            t.annotations.readOnlyHint &&
            t.annotations.untrustedContentHint &&
            t.inputSchema.type === "object",
        ),
        terms: Array.from(tools.values()).every(
          (t) =>
            t.description.split(" ").at(-1) ===
            "(https://models.wardnai.dev/legal/terms).",
        ),
        estimate: await run("estimate_cost", { ...key, input_tokens: 1000 }),
        history: await run("list_changes", key),
        matches,
        found,
        notices,
        compared,
      });
    });
  });
  await page.goto("/");
  const root = page.locator("html");
  await expect(root).toHaveAttribute(
    "data-tool-names",
    "compare_models,estimate_cost,find_replacements,get_model,list_changes,search_models",
  );
});

test("WebMCP exposes the API wait to a throttled agent", async ({ page }) => {
  await page.route("**" + getSearchModelsUrl({ q: "inkling" }), (route) =>
    route.fulfill({
      status: 429,
      headers: {
        "retry-after": "1",
        "access-control-expose-headers": "Retry-After",
      },
      json: { detail: "Too many requests" } satisfies CatalogError,
    }),
  );
  await page.evaluate(() => document.dispatchEvent(new Event("lookup-once")));
  await expect(page.locator("html")).toHaveAttribute(
    "data-tool-error",
    "Too many requests. Try again in 1 second.",
  );
});

test("WebMCP tools expose real read-only catalog lookups when supported", async ({
  page,
}) => {
  const root = page.locator("html");
  const search = page.waitForResponse(
    "**" +
      getSearchModelsUrl({
        provider: "cerebras",
        capability: ["tools", "vision"],
      }),
  );
  await page.evaluate(() => {
    document.dispatchEvent(new Event("run-lookup"));
  });
  expect((await search).ok()).toBe(true);
  await expect(root).toHaveAttribute("data-tool-result", /.+/);
  const result: unknown = JSON.parse(
    (await root.getAttribute("data-tool-result"))!,
  );
  expect(result).toMatchObject({
    safe: true,
    terms: true,
    estimate: { currency: "USD" },
    history: { items: [] },
    matches: {
      results: expect.arrayContaining([
        expect.objectContaining({ upstream_id: "inkling-2-small" }),
      ]),
    },
    notices: {
      retirement: "2027-02-10",
      replacements: expect.arrayContaining(["gpt-image-2.6-flare"]),
    },
  });
  expect(result).toHaveProperty(
    "found.models.0",
    expect.objectContaining({
      upstream_id: "inkling-2-small",
      capabilities: expect.objectContaining({ tools: true }),
    }),
  );
  expect(result).toHaveProperty(
    "compared.models.1",
    expect.objectContaining({
      provider: "fireworks",
      upstream_id: "accounts/fireworks/models/glm-5p3",
    }),
  );
});
