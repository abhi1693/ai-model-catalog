import { expect, test } from "./fixtures";
import { getSearchModelsUrl } from "../src/api/catalog";

test("WebMCP tools expose real read-only catalog lookups when supported", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const tools = new Map();
    Object.defineProperty(document, "modelContext", {
      configurable: true,
      value: {
        registerTool(tool: { name: string }, options: { signal: AbortSignal }) {
          if (tools.has(tool.name)) throw new Error("duplicate WebMCP tool");
          tools.set(tool.name, tool);
          options.signal.addEventListener(
            "abort",
            () => tools.delete(tool.name),
            { once: true },
          );
          document.documentElement.dataset.toolNames = Array.from(tools.keys())
            .sort()
            .join(",");
        },
      },
    });
    document.addEventListener("run-lookup", async () => {
      const tool = tools.get("search_models");
      const params = { provider: "cerebras", capability: ["tools", "vision"] };
      const matches = await tool.execute(params);
      const key = { provider: "cerebras", upstream_id: "inkling-2-small" };
      const found = await tools.get("get_model").execute(key);
      const notices = await tools
        .get("find_replacements")
        .execute({ provider: "openai", upstream_id: "gpt-image-2" });
      const compared = await tools.get("compare_models").execute({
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
        estimate: (
          await tools
            .get("estimate_cost")
            .execute({ ...key, input_tokens: 1000 })
        ).currency,
        history: (await tools.get("list_changes").execute(key)).items,
        matches: matches.results,
        model: found.models[0],
        notices,
        second: compared.models[1],
      });
    });
  });
  await page.goto("/");
  const root = page.locator("html");
  await expect(root).toHaveAttribute(
    "data-tool-names",
    "compare_models,estimate_cost,find_replacements,get_model,list_changes,search_models",
  );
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
  expect(
    JSON.parse((await root.getAttribute("data-tool-result"))!),
  ).toMatchObject({
    safe: true,
    estimate: "USD",
    history: [],
    matches: expect.arrayContaining([
      expect.objectContaining({ upstream_id: "inkling-2-small" }),
    ]),
    model: { upstream_id: "inkling-2-small", capabilities: { tools: true } },
    notices: {
      retirement: "2027-02-10",
      replacements: expect.arrayContaining(["gpt-image-2.6-flare"]),
    },
    second: {
      provider: "fireworks",
      upstream_id: "accounts/fireworks/models/glm-5p3",
    },
  });
});
