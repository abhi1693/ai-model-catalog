import { apiOrigin } from "./api";
import { test, expect } from "./fixtures";
import {
  getGetModelUrl,
  getGetIndexUrl,
  getGetShardUrl,
  getCompareModelsUrl,
  type Manifest,
} from "../src/api/catalog";
import { createHash } from "node:crypto";

const imageURL = getGetModelUrl({
  provider: "openai",
  upstream_id: "gpt-image-2",
});
test("only image pricing waits while the identity and replacement notice remain usable", async ({
  page,
}) => {
  let release!: () => void;
  const ready = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**" + imageURL, async (route) => {
    await ready;
    await route.continue();
  });
  await page.goto("/providers/openai");
  await page.getByRole("searchbox").fill("gpt-image-2");
  const row = page.getByRole("row").filter({
    has: page.getByRole("button", { name: "gpt-image-2", exact: true }),
  });
  await expect(row).toContainText("$5.00");
  await expect(row).toContainText("$8.00");
  await expect(row).toContainText("$30.00");
  await expect(row).not.toContainText("View rates");
  await row.getByRole("button", { name: "gpt-image-2", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(
    dialog.getByRole("status", { name: "Loading pricing" }),
  ).toBeVisible();
  await expect(dialog).toContainText("gpt-image-2.6-sunburst");
  await expect(
    dialog.getByRole("button", { name: "Copy model ID" }),
  ).toBeEnabled();
  release();
  const grid = dialog.getByRole("table", { name: "Pricing" });
  await expect(grid.getByRole("row", { name: /Text/ })).toContainText("$5.00");
  await expect(grid.getByRole("row", { name: /Image/ })).toContainText(
    "$30.00",
  );
  await expect(grid.getByRole("row", { name: /Image/ })).toContainText("$2.00");
  await dialog.getByRole("link", { name: "Full specs" }).click();
  await expect(page).toHaveURL(/\/models\/openai\/gpt-image-2$/);
  await expect(
    page.getByRole("heading", { name: "API protocols" }),
  ).toBeVisible();
  await expect(
    page.getByText("https://api.openai.com/v1", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText(/batch/i).first()).toBeVisible();
});

test("failed detail lookup leaves the listing usable and can be retried", async ({
  page,
}) => {
  await page.route("**" + imageURL, (route) =>
    route.fulfill({ status: 503, json: { detail: "Unavailable" } }),
  );
  await page.goto("/providers/openai");
  await page.getByRole("searchbox").fill("gpt-image-2");
  await page.getByRole("button", { name: "gpt-image-2", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("alert")).toContainText(
    "Could not load pricing",
  );
  await page.unroute("**" + imageURL);
  await dialog.getByRole("button", { name: "Retry" }).click();
  await expect(dialog.getByRole("table", { name: "Pricing" })).toContainText(
    "$30.00",
  );
});

test("full specs preserve time-based cache writes, modes and each protocol on a phone", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await page.goto("/models/openai/gpt-6.2-sol");
  await expect(page.getByRole("table", { name: "Pricing" })).toContainText(
    "30m",
  );
  await expect(page.getByRole("table", { name: "Pricing" })).toContainText(
    "12h",
  );
  expect(
    await page
      .getByRole("table", { name: "Pricing", exact: true })
      .evaluate((el) => el.scrollWidth - el.parentElement!.clientWidth),
  ).toBeLessThanOrEqual(1);
  await expect(
    page.getByRole("heading", { name: "API protocols" }),
  ).toBeVisible();
  await expect(
    page.getByText("chat-completions", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("responses", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Modes" })).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
});

test("advanced model filters combine, clear, and respect explicit plans", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "More filters" }).click();
  for (const [name, value] of [
    ["Model type", "Image"],
    ["Output modality", "Image"],
  ]) {
    await page.getByRole("combobox", { name, exact: true }).click();
    await page.getByRole("option", { name: value, exact: true }).click();
    await page.keyboard.press("Escape");
  }
  await page.getByRole("button", { name: "With pricing", exact: true }).click();
  await page.getByRole("searchbox").fill("gpt-image-2");
  await expect(
    page.getByRole("button", { name: "gpt-image-2", exact: true }).first(),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Clear filters", exact: true })
    .click();
  await expect(page.getByRole("searchbox")).toHaveValue("");
  await expect(
    page.getByRole("button", { name: "With pricing", exact: true }),
  ).toHaveAttribute("aria-pressed", "false");
  await page.getByRole("searchbox").fill("openai-codex/");
  await expect(page.getByText("No matching models")).toBeVisible();
  await page
    .getByRole("button", { name: "Include subscription plans" })
    .click();
  await expect(page.getByRole("row").nth(1)).toContainText("Subscription");
  await expect(page.getByRole("row").nth(1)).not.toContainText("$0.00");
  await page.goto("/providers/openai-codex");
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/codex/i);
  await expect(page.getByRole("row").nth(1)).toContainText("Subscription");
});

for (const width of [390, 1440]) {
  test(
    "compare exact provider offerings across searches at " + width,
    async ({ page }) => {
      await page.setViewportSize({ width, height: 820 });
      await page.goto("/");
      for (const id of ["cerebras/inkling-2-small", "openai/gpt-6.2-sol"]) {
        await page.getByRole("searchbox").fill(id);
        await page
          .getByRole("row")
          .filter({ has: page.locator('a[href="/models/' + id + '"]') })
          .getByRole("button", { name: "Add to comparison" })
          .click();
        await expect(page.getByRole("dialog")).toHaveCount(0);
      }
      const action = page.getByRole("button", { name: "Compare 2 models" });
      await action.click();
      const dialog = page.getByRole("dialog", { name: "Compare models" });
      await expect(dialog.getByRole("columnheader")).toHaveText([
        "Model",
        /Cerebras.*inkling-2-small$/,
        /OpenAI.*gpt-6.2-sol$/,
      ]);
      await expect(
        dialog.getByRole("row", { name: /Input price/ }),
      ).toContainText("$0.19");
      await expect(
        dialog.getByRole("row", { name: /Input price/ }),
      ).toContainText("$2.00");
      await expect(
        dialog.getByRole("row", { name: /Capabilities/ }),
      ).toContainText("Tools");
      await dialog
        .getByRole("button", { name: "Close comparison" })
        .press("Tab");
      await expect(
        dialog.getByRole("link", { name: "Inkling 2 Small" }),
      ).toBeFocused();
      const grid = dialog.getByRole("region", { name: "Model differences" });
      if (await grid.evaluate((el) => el.scrollWidth > el.clientWidth)) {
        await page.keyboard.press("ArrowRight");
        await expect
          .poll(() => grid.evaluate((el) => el.scrollLeft))
          .toBeGreaterThan(0);
      }
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
      await page.keyboard.press("Escape");
      await expect(action).toBeFocused();
      await page.getByRole("button", { name: "Clear comparison" }).click();
      await expect(action).toHaveCount(0);
    },
  );
}

test("agents discover the index and detailed image prices on the public origin", async ({
  request,
}) => {
  const index = await request.get(apiOrigin + getGetIndexUrl());
  const { providers }: Manifest = await index.json();
  const shard = await request.get(apiOrigin + getGetShardUrl("cerebras"));
  const data = await shard.body();
  expect(data.length).toBe(providers.cerebras.bytes);
  expect(createHash("sha256").update(data).digest("hex")).toBe(
    providers.cerebras.sha256,
  );
  const etag = shard.headers().etag;
  expect(
    (
      await request.get(apiOrigin + providers.cerebras.path, {
        headers: { "If-None-Match": etag },
      })
    ).status(),
  ).toBe(304);
  const agentText = await (await request.get("/llms.txt")).text();
  expect(agentText).toContain(apiOrigin + getGetIndexUrl());
  expect(agentText).toContain(
    getCompareModelsUrl({
      ids: ["cerebras/inkling-2-small", "openai/gpt-6.2-sol"],
    }),
  );
  const text = await (
    await request.get("/models/openai/gpt-image-2.md")
  ).text();
  expect(text).toMatch(/Image output.*\$30/);
  expect(text).not.toContain("Price unknown");
});

test("selection is capped at five and recovers after a comparison error", async ({
  page,
}) => {
  await page.goto("/");
  const add = page.getByRole("button", { name: "Add to comparison" });
  await add.first().click();
  await expect(
    page.getByRole("button", { name: "Compare 1 model", exact: true }),
  ).toBeDisabled();
  for (let i = 1; i < 5; i++) await add.first().click();
  await expect(add.first()).toBeDisabled();
  await page.route("**/v1/compare?**", (route) =>
    route.fulfill({ status: 503, json: { detail: "Source offline" } }),
  );
  await page.getByRole("button", { name: "Compare 5 models" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("alert")).toContainText(
    "Could not load comparison",
  );
  await page.unroute("**/v1/compare?**");
  await dialog.getByRole("button", { name: "Retry" }).click();
  await expect(dialog.getByRole("columnheader")).toHaveCount(6);
  await dialog.getByRole("button", { name: "Close comparison" }).click();
  await page
    .getByRole("button", { name: "Remove from comparison", exact: true })
    .first()
    .click();
  await expect(add.first()).toBeEnabled();
  await expect(
    page.getByRole("button", { name: "Compare 4 models" }),
  ).toBeEnabled();
});

test("TTS rates appear inline and as a single complete row in the dialog", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("searchbox").fill("openai/gpt-4o-mini-tts");
  const row = page
    .getByRole("row")
    .filter({ has: page.locator('a[href="/models/openai/gpt-4o-mini-tts"]') });
  await expect(row.getByRole("cell").nth(2)).toContainText("$0.60");
  await expect(row.getByRole("cell").nth(2)).toContainText("Text");
  await expect(row.getByRole("cell").nth(3)).toContainText("$12.00");
  await expect(row.getByRole("cell").nth(3)).toContainText("Audio");
  await expect(row).not.toContainText("View rates");
  await row
    .getByRole("button", { name: "GPT-4o Mini TTS", exact: true })
    .click();
  const table = page
    .getByRole("dialog")
    .getByRole("table", { name: "Pricing" });
  await expect(table.getByRole("columnheader")).toHaveText([
    "Text input",
    "Audio output",
  ]);
  await expect(table.getByRole("cell")).toHaveText(["$0.60", "$12.00"]);
  await expect(table.locator("tbody tr")).toHaveCount(1);
  await page.setViewportSize({ width: 320, height: 700 });
  await expect(table).toBeVisible();
  expect(
    await table.evaluate(
      (el) => el.scrollWidth - el.parentElement!.clientWidth,
    ),
  ).toBeLessThanOrEqual(1);
});

test("the model page uses desktop space, puts developer links first and keeps its content on phones", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1920, height: 890 });
  await page.goto("/models/cerebras/gpt-oss-120b");
  const pricing = page.getByRole("table", { name: "Pricing", exact: true });
  const details = page.getByRole("heading", { name: "Model details" });
  const api = page.getByRole("heading", { name: "API protocols" });
  await expect(api).toBeVisible();
  expect(
    (await page.getByRole("main").boundingBox())!.width,
  ).toBeGreaterThanOrEqual(1150);
  expect((await details.boundingBox())!.x).toBeGreaterThan(
    (await pricing.boundingBox())!.x + 460,
  );
  await expect(api).toBeInViewport();
  await expect(
    page.getByRole("link", { name: "Markdown", exact: true }),
  ).toBeInViewport();
  await expect(
    page.getByRole("link", { name: "JSON", exact: true }),
  ).toBeInViewport();
  await expect(page.getByRole("button", { name: "Copy model ID" })).toHaveText(
    /gpt-oss-120b/,
  );
  await expect(
    page.getByRole("button", { name: "Copy canonical ID" }),
  ).toContainText("openai/gpt-oss-120b");
  for (const width of [1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 790 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await expect(
      page.getByRole("heading", { name: "Reported benchmarks" }),
    ).toBeVisible();
  }
});

test("wide token price headers stay readable inside both desktop columns", async ({
  page,
}) => {
  await page.goto("/models/openai/gpt-6.2-sol");
  for (const width of [961, 1024, 1120, 1280, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    const grid = page.getByRole("table", { name: "Pricing", exact: true });
    await expect(grid).toContainText("12h");
    expect(
      await grid.evaluate(
        (el) => el.scrollWidth - el.parentElement!.clientWidth,
      ),
      "table overflow at " + width,
    ).toBeLessThanOrEqual(1);
  }
});

test("a single result uses the available space and omits disabled page navigation", async ({
  page,
}) => {
  await page.goto("/providers/openai");
  await page.getByRole("searchbox").fill("gpt-4o-mini-tts");
  await page
    .getByRole("button", { name: "GPT-4o Mini TTS", exact: true })
    .waitFor();
  await expect(page.getByRole("button", { name: "Next page" })).toHaveCount(0);
});

test("a developer can copy the provider endpoint and expand protocol settings", async ({
  page,
}) => {
  await page.goto("/models/cerebras/gpt-oss-120b");
  await page.evaluate(() =>
    Object.defineProperty(navigator, "clipboard", {
      value: {
        writeText: async (s: string) => {
          document.body.dataset.copied = s;
        },
      },
    }),
  );
  const endpoint = page.getByRole("button", {
    name: "Copy chat-completions base URL",
  });
  await endpoint.click();
  await expect(page.locator("body")).toHaveAttribute(
    "data-copied",
    "https://api.cerebras.ai/v1",
  );
  const options = page.getByRole("button", { name: "Protocol options" });
  await expect(options).toHaveAttribute("aria-expanded", "false");
  await options.click();
  await expect(options).toHaveAttribute("aria-expanded", "true");
  await expect(
    page.getByText("auto, none, required, tool", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("JSON mode", { exact: true })).toBeVisible();
  await options.click();
  await expect(
    page.getByText("auto, none, required, tool", { exact: true }),
  ).toBeHidden();
});

test("pricing and limits follow the model heading on the page", async ({
  page,
}) => {
  await page.goto("/models/cerebras/inkling-2-small");
  await expect(
    page.getByRole("heading", { level: 2, name: /^Pricing/ }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { level: 2, name: /^Limits/ }),
  ).toBeVisible();
});

test("the model page presents request modes without raw JSON or duplicate price tiers", async ({
  page,
}) => {
  await page.goto("/models/openai/gpt-6.2-sol");
  const modes = page.getByRole("heading", { name: "Modes" }).locator("+ div");
  await expect(modes).toContainText("service_tier = priority");
  await expect(modes).toContainText("reasoning.mode = pro");
  await expect(modes).not.toContainText('{"');
  await expect(
    page.getByRole("table", { name: "Pricing", exact: true }),
  ).toContainText("> 272,000");
  const conditions = page
    .getByRole("heading", { name: "Pricing conditions" })
    .locator("+ div");
  await expect(conditions).toContainText("Batch");
  await expect(conditions).toContainText("ultrafast");
  await expect(conditions).not.toContainText("Context > 272,000");
});

test("media pricing is consistent in link previews and structured search results", async ({
  page,
}) => {
  await page.goto("/models/openai/gpt-4o-mini-tts");
  const description = await page
    .locator('meta[name="description"]')
    .getAttribute("content");
  expect(description).toContain("$0.60 text input");
  expect(description).toContain("$12.00 audio output");
  expect(description).toContain("per 1M tokens");
  await expect(page.locator('meta[property="og:description"]')).toHaveAttribute(
    "content",
    description!,
  );
  const data = JSON.parse(
    (await page
      .locator("script[type='application/ld+json']")
      .first()
      .textContent())!,
  );
  expect(data.description).toEqual(description);
});
