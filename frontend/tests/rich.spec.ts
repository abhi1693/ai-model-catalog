import { apiOrigin } from "./api";
import { expect, test } from "./fixtures";
import {
  getCompareModelsUrl,
  getGetIndexUrl,
  getGetModelUrl,
  getGetShardUrl,
  getIndex,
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
  await expect(
    page.getByRole("link", { name: "Provider JSON" }),
  ).toHaveAttribute("target", "_blank");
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
  const conditions = page.getByRole("region", { name: "Pricing conditions" });
  await expect(conditions.getByText("Batch", { exact: true })).toBeVisible();
  await expect(conditions).toContainText("50%");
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
  const { providers } = await getIndex();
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
  const copyId = page.getByRole("button", { name: "Copy model ID" });
  await expect(copyId).toHaveText(/gpt-oss-120b/);
  await expect(copyId).toHaveAccessibleName("Copy model ID gpt-oss-120b");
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
  await expect(conditions).toContainText("Ultrafast");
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
  const data: unknown = JSON.parse(
    (await page
      .locator("script[type='application/ld+json']")
      .first()
      .textContent())!,
  );
  expect(data).toHaveProperty("description", description);
});

test("direct image listings show fixed prices and explain unavailable ones", async ({
  page,
}) => {
  await page.goto("/providers/deepinfra");
  const search = page.getByRole("searchbox");
  await search.fill("remove_background_guided");
  const opener = page.getByRole("button", {
    name: "Bria/remove_background_guided",
    exact: true,
  });
  await opener.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Remove a background with a prompt.");
  await expect(dialog.getByRole("table", { name: "Pricing" })).toContainText(
    "$0.03",
  );
  await expect(dialog).toContainText("USD per image");
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
  await search.fill("sample/variable");
  await page
    .getByRole("button", { name: "sample/variable", exact: true })
    .click();
  await expect(dialog).toContainText("No verified rate");
  await expect(dialog).not.toContainText("$0.00");
});

test("the listing source and check time sit quietly inside Model details", async ({
  page,
}) => {
  await page.goto("/models/cerebras/gpt-oss-120b");
  const details = page.getByRole("region", { name: "Full specifications" });
  const source = details
    .getByRole("term")
    .filter({ hasText: /^Listing source$/ });
  await expect(source).toBeVisible();
  const row = source.locator("..");
  await expect(row.getByText("Official", { exact: true })).toBeVisible();
  const rates = page.getByRole("group", { name: "Current price source" });
  await expect(rates.getByText("Official", { exact: true })).toBeVisible();
  await expect(rates.getByRole("link")).toHaveAttribute(
    "href",
    /api\.cerebras\.ai/,
  );
  await expect(rates.locator("time")).toHaveAttribute("datetime", /T/);
  const link = row.getByRole("link");
  await expect(link).toHaveAttribute("href", /^https:\/\//);
  await expect(link).toHaveCSS(
    "color",
    await source.evaluate((el) => getComputedStyle(el).color),
  );
  const checked = row.locator("time");
  await expect(checked).toHaveAttribute("datetime", /T/);
  await expect(checked).toHaveText(/\d\d:\d\d UTC/);
  await expect(
    details.getByRole("button", { name: "Copy canonical ID" }),
  ).toContainText("openai/gpt-oss-120b");
  await expect(page.getByRole("article").locator("footer")).toHaveCount(0);
  for (const width of [1440, 961, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 860 });
    expect((await row.boundingBox())!.y).toBeLessThan(
      (await details
        .getByRole("heading", { name: "API protocols" })
        .boundingBox())!.y,
    );
    expect(
      await row.evaluate((el) => el.scrollWidth - el.clientWidth),
    ).toBeLessThanOrEqual(1);
  }
});

test("capabilities and parameters stay visible in the sidebar between the facts and API protocols", async ({
  page,
}) => {
  await page.goto("/models/cerebras/gpt-oss-120b");
  const section = page.getByRole("region", { name: "Full specifications" });
  const headings = section.getByRole("heading", { level: 2 });
  await expect(headings.nth(1)).toHaveText("Capabilities");
  await expect(headings.nth(2)).toHaveText("Parameters");
  await expect(headings.nth(3)).toHaveText("API protocols");
  const capabilities = section.getByRole("list", { name: "Capabilities" });
  const parameters = section.getByRole("list", { name: "Parameters" });
  await expect(capabilities.getByText("Tools", { exact: true })).toBeVisible();
  await expect(capabilities.getByText("Vision", { exact: true })).toHaveCount(
    0,
  );
  await expect(
    parameters.getByText("temperature", { exact: true }),
  ).toBeVisible();
  const effort = section.getByRole("list", { name: "Reasoning effort" });
  await expect(effort.getByText("Low", { exact: true })).toBeVisible();
  for (const width of [1440, 961, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 890 });
    expect((await capabilities.boundingBox())!.y).toBeLessThan(
      (await effort.boundingBox())!.y,
    );
    expect((await effort.boundingBox())!.y).toBeLessThan(
      (await parameters.boundingBox())!.y,
    );
    for (const list of [capabilities, effort, parameters]) {
      expect(
        await list.evaluate((el) => el.scrollWidth - el.clientWidth),
      ).toBeLessThanOrEqual(1);
      expect(
        await list.evaluate((el) =>
          Array.from(el.children).every(
            (item) =>
              item.getBoundingClientRect().bottom <=
              el.getBoundingClientRect().bottom + 1,
          ),
        ),
      ).toBe(true);
    }
  }
  await expect(page.getByRole("heading", { name: "Capabilities" })).toHaveCount(
    1,
  );
  await expect(page.getByRole("heading", { name: "Parameters" })).toHaveCount(
    1,
  );
});

test("support chips match and use the available width before wrapping", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1920, height: 890 });
  await page.goto("/models/gemini/gemini-2.5-flash-lite");
  const sidebar = page.getByRole("region", { name: "Full specifications" });
  const capabilities = sidebar.getByRole("list", { name: "Capabilities" });
  const parameters = sidebar.getByRole("list", { name: "Parameters" });
  const first = capabilities.getByRole("listitem").first();
  const structured = capabilities.getByText("Structured outputs", {
    exact: true,
  });
  await expect(structured).toBeVisible();
  expect((await structured.boundingBox())!.y).toBeLessThan(
    (await first.boundingBox())!.y + 5,
  );
  await expect(capabilities.locator("svg")).toHaveCount(0);
  const param = parameters.getByRole("listitem").first();
  for (const property of [
    "background-color",
    "border-radius",
    "padding",
    "height",
    "font-family",
    "font-size",
    "color",
  ]) {
    await expect(first).toHaveCSS(
      property,
      await param.evaluate(
        (el, property) => getComputedStyle(el).getPropertyValue(property),
        property,
      ),
    );
  }
  for (const width of [1440, 1024, 768, 480, 390, 320]) {
    await page.setViewportSize({ width, height: 840 });
    for (const list of [capabilities, parameters]) {
      const overflow = await list.evaluate(
        (e) => e.scrollWidth - e.clientWidth,
      );
      expect(overflow).toBeLessThanOrEqual(1);
      expect(
        await list.evaluate((el) =>
          [...el.children].every(
            (chip) => chip.clientHeight === el.firstElementChild!.clientHeight,
          ),
        ),
      ).toBe(true);
    }
  }
});

test("weight variants and resources stay readable and accessible on a narrow screen", async ({
  page,
}) => {
  await page.goto("/models/cerebras/gpt-oss-120b");
  const details = page.getByRole("region", { name: "Full specifications" });
  for (const [name, path] of [
    ["Hugging Face NVFP4", "weights/nvfp4"],
    ["Hugging Face MXFP8", "weights/mxfp8"],
    ["Announcement", "news"],
    ["Model card", "card"],
  ]) {
    const link = details.getByRole("link", { name, exact: true });
    await expect(link).toHaveAttribute("target", "_blank");
    await expect(link).toHaveAttribute("href", "https://example.org/" + path);
    await link.focus();
    await expect(link).toBeFocused();
  }
  for (const width of [1280, 1024, 390, 320]) {
    await page.setViewportSize({ width, height: 780 });
    const bounds = await details
      .getByRole("link", { name: "Model card" })
      .boundingBox();
    expect(bounds?.height).toBeGreaterThanOrEqual(32);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
  }
});
