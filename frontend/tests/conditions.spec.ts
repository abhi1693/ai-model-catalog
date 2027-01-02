import { chooseOption } from "./choices";
import { expect, test } from "./fixtures";

test("compare service tiers within a prompt size, then check cache durations", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 780 });
  await page.goto("/models/openai/gpt-6.2-astra");
  const group = page.getByRole("region", { name: "Pricing conditions" });
  const size = group.getByRole("group", { name: "Prompt size" });
  await expect(
    size.getByRole("button", { name: /Up to 272,000/ }),
  ).toHaveAttribute("aria-pressed", "true");
  const batch = group.getByRole("row", { name: /Batch/ });
  await expect(batch.getByRole("cell")).toHaveText(["$0.50", "$2.50"]);
  const promo = group.getByRole("row", {
    name: /Ultrafast.*Before Mar 1, 2027/,
  });
  await expect(promo).toContainText("08:00 UTC");
  await expect(promo.getByRole("cell")).toHaveText(["$3.00", "$15.00"]);
  const large = size.getByRole("button", { name: /Over 272,000/ });
  await large.focus();
  await page.keyboard.press("Space");
  await expect(large).toHaveAttribute("aria-pressed", "true");
  await expect(batch.getByRole("cell")).toHaveText(["$1.00", "$3.75"]);
  await expect(promo.getByRole("cell")).toHaveText(["$6.00", "$22.50"]);
  await group.getByRole("button", { name: "Cache rates" }).click();
  await expect(group.getByRole("columnheader")).toHaveText([
    "Tier",
    "Read",
    "Write · 30m",
    "Write · 12h",
  ]);
  await expect(promo.getByRole("cell")).toHaveText([
    "$0.60",
    "$7.50",
    "$15.00",
  ]);
  await expect(batch.getByRole("cell")).toHaveText(["$0.10", "—", "—"]);
  await expect(group).toContainText("From Mar 1, 2027");
  await expect(group).toContainText("30% off");
  await expect(group).toContainText("No batch or streaming");
  await expect(group).not.toContainText("Date >");
  expect(await group.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
    true,
  );
  expect(
    await group.getByRole("cell").evaluateAll((cells) =>
      cells.every((cell) => {
        const range = document.createRange();
        range.selectNodeContents(cell);
        return range.getClientRects().length === 1;
      }),
    ),
  ).toBe(true);
  await group.getByRole("button", { name: "Token rates" }).click();
  await expect(batch.getByRole("cell")).toHaveText(["$1.00", "$3.75"]);
});

test("a weekly schedule appears once alongside peak and off-peak costs", async ({
  page,
}) => {
  await page.goto("/models/deepseek/sample-flash");
  const table = page.getByRole("table", { name: "Text rates" });
  await expect(
    table.getByRole("row", { name: /^Peak/ }).getByRole("cell"),
  ).toHaveText(["$1.00", "$4.00", "$0.10"]);
  await expect(
    table.getByRole("row", { name: /Off-peak/ }).getByRole("cell"),
  ).toHaveText(["$0.50", "$2.00", "$0.05"]);
  await expect(page.getByText(/01:00–04:00.*06:00–10:00 UTC/)).toHaveCount(1);
  await expect(page.getByText(/Chinese public holidays/)).toHaveCount(1);
});

test("compare video prices in the same resolution without decoding flags", async ({
  page,
}) => {
  await page.goto("/models/vercel/sample/tokens");
  const table = page.getByRole("table", { name: "Video rates" });
  await expect(table.getByRole("columnheader")).toHaveText([
    "Resolution",
    "Without input video",
    "With input video",
  ]);
  await expect(
    table.getByRole("row", { name: /720p/ }).getByRole("cell"),
  ).toHaveText(["$7.00", "$4.30"]);
  await page.goto("/models/vercel/sample/render");
  await expect(table.getByRole("row", { name: /1080p/ })).toContainText(
    "$0.30",
  );
  await expect(table.getByRole("row", { name: /720p/ })).toContainText("$0.15");
});

test("discounts, surcharges and cache-only changes retain scope and units", async ({
  page,
}) => {
  await page.goto("/models/anthropic/claude-haiku-5-5");
  const group = page.getByRole("region", { name: "Pricing conditions" });
  await expect(group).toContainText("50% off text rates");
  await expect(group).toContainText("US region");
  await expect(group).toContainText("+10% on text rates");
  await page.goto("/models/vercel/sample/voice");
  await expect(group).toContainText("+$0.0001");
  await expect(group).toContainText("per second");
  await page.goto("/models/gemini/gemini-4-carbon");
  await group.getByRole("button", { name: "Cache rates" }).click();
  await expect(group).toContainText("From Jan 12, 2027");
  await expect(
    group.getByRole("row", { name: /Flex.*From Jan 12, 2027/ }),
  ).toContainText("$2.50");
});

test("a non-global region and the scope of nested discounts are understandable", async ({
  page,
}) => {
  await page.goto("/models/openai/gpt-6.2-sol");
  const group = page.getByRole("region", { name: "Pricing conditions" });
  await expect(group).toContainText("Regional processing");
  await expect(group).toContainText(
    "50% off text input, cache reads and output",
  );
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await chooseOption(page, "Region", "regional");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("$0.0044");
});

test("see both sides of a dated price change and explicit cache storage units", async ({
  page,
}) => {
  await page.goto("/models/gemini/gemini-example");
  const group = page.getByRole("region", { name: "Pricing conditions" });
  await group.getByRole("button", { name: "Before Feb 1, 2027" }).click();
  const row = group.getByRole("row", { name: /Priority/ });
  await expect(row.getByRole("cell")).toHaveText(["$6.00", "$18.00"]);
  await group.getByRole("button", { name: "From Feb 1, 2027" }).click();
  await expect(row.getByRole("cell")).toHaveText(["$12.00", "$36.00"]);
  await group.getByRole("button", { name: "Cache rates" }).click();
  await expect(row.getByRole("cell")).toHaveText(["$4.00", "$12.00", "$8.00"]);
  await expect(group).toContainText("per 1M token-hours");
  await expect(group).toContainText("Explicit cache");
});

test("compare audio and silent video costs, then reveal remaining resolutions", async ({
  page,
}) => {
  await page.goto("/models/vercel/sample/video");
  const group = page.getByRole("region", { name: "Pricing conditions" });
  await expect(group.getByRole("columnheader")).toHaveText([
    "Resolution",
    "Without audio",
    "With audio",
  ]);
  await expect(
    group.getByRole("row", { name: /240p/ }).getByRole("cell"),
  ).toHaveText(["$0.0005", "$0.001"]);
  await expect(group.getByRole("row", { name: /2160p/ })).toHaveCount(0);
  await group
    .getByRole("button", { name: "Show 1 more rate", exact: true })
    .click();
  await expect(group.getByRole("row", { name: /2160p/ })).toBeVisible();
  await group.getByRole("button", { name: "Show fewer rates" }).click();
  await expect(group.getByRole("row", { name: /2160p/ })).toHaveCount(0);
});

function lineCount(cell: Element) {
  const range = document.createRange();
  range.selectNodeContents(cell);
  return new Set(Array.from(range.getClientRects(), (rect) => rect.top)).size;
}

test("mobile image pricing keeps the reasoning heading and amounts intact", async ({
  page,
}) => {
  await page.goto("/models/perplexity-orchestrator/google/nano-banana-3");
  const table = page.getByRole("table", { name: "Pricing per 1M tokens" });
  await expect(table.getByRole("columnheader")).toHaveText([
    "Per 1M tokens",
    "Input",
    "Cache read",
    "Output",
    "Reasoning",
  ]);
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 800 });
    expect(
      await table.evaluate(
        (el) => el.scrollWidth - el.parentElement!.clientWidth,
      ),
    ).toBeLessThanOrEqual(1);
    const unit = table.getByRole("columnheader", { name: "Per 1M tokens" });
    expect(await unit.evaluate(lineCount)).toBeLessThanOrEqual(2);
    for (const cell of [
      table.getByRole("columnheader", { name: "Reasoning" }),
      table.getByRole("cell", { name: "$30.00" }),
    ]) {
      expect(await cell.evaluate(lineCount)).toBe(1);
    }
  }
});

test("multimodal tabs share their heading row and each allowance sits beside its charge", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models/gemini/gemini-2.5-flash-lite");
  const section = page.getByRole("region", { name: "Pricing conditions" });
  await expect(section).toBeVisible();
  const title = section.getByRole("heading", { name: /^Text/ });
  const tabs = section.getByRole("button", { name: "Cache rates" }).first();
  const row = await title.boundingBox(),
    control = await tabs.boundingBox(),
    bounds = await section.boundingBox();
  expect(
    Math.abs(row!.y + row!.height / 2 - control!.y - control!.height / 2),
  ).toBeLessThan(3);
  expect(control!.x + control!.width).toBeGreaterThan(
    bounds!.x + bounds!.width - 10,
  );
  const media = page.getByRole("table", {
    name: /Additional rates per 1M tokens/,
  });
  await expect(media.getByRole("columnheader")).toHaveText([
    "Per 1M tokens",
    "Input",
    "Cache read",
    "Cache write",
  ]);
  await expect(
    media.getByRole("row", { name: /Audio/ }).getByRole("cell"),
  ).toHaveText(["$0.30", "$0.03", "—"]);
  await expect(
    media.getByRole("row", { name: /Image/ }).getByRole("cell"),
  ).toHaveText(["$0.10", "$0.01", "$0.10"]);
  const search = page.getByRole("table", {
    name: "Additional rates per 1,000 grounded prompts",
  });
  await expect(search.getByRole("row", { name: /Web search/ })).toContainText(
    "1,500 per day",
  );
  await expect(search.getByRole("row", { name: /Maps search/ })).toContainText(
    "$25.00",
  );
  await tabs.click();
  await expect(
    section.getByRole("table", { name: "Text cache rates" }),
  ).toBeVisible();
  await expect(
    section.getByRole("table", { name: "Image rates" }),
  ).toBeVisible();
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 840 });
    for (const table of [media, search])
      expect(
        await table.evaluate(
          (e) => e.scrollWidth - e.parentElement!.clientWidth,
        ),
      ).toBeLessThanOrEqual(1);
    expect(
      await section.evaluate((e) => e.scrollWidth - e.clientWidth),
    ).toBeLessThanOrEqual(1);
    const actions = page.getByRole("region", { name: "Price sources" });
    expect(
      (await actions
        .getByRole("button", { name: "Estimate cost" })
        .boundingBox())!.y,
    ).toEqual(
      (await actions
        .getByRole("button", { name: "Price history" })
        .boundingBox())!.y,
    );
    const cell = media.getByRole("cell", { name: "$0.30", exact: true });
    expect(await cell.evaluate(lineCount)).toBe(1);
    const heading = await title.boundingBox(),
      toggle = await tabs.boundingBox();
    expect(
      Math.abs(
        heading!.y + heading!.height / 2 - toggle!.y - toggle!.height / 2,
      ),
    ).toBeLessThan(3);
  }
});

test("a replaced long-context table does not inherit short-context cache durations", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 840 });
  await page.goto("/models/openai/gpt-6.2-astra");
  const pricing = page.getByRole("table", { name: "Pricing", exact: true });
  await expect(
    pricing.getByRole("row", { name: /Cache write · 30m/ }).getByRole("cell"),
  ).toHaveText(["$1.25", "—"]);
  await expect(
    pricing.getByRole("row", { name: /Cache write · 12h/ }).getByRole("cell"),
  ).toHaveText(["$2.50", "—"]);
});

test("route prices include long prompts and independent cache charges in history", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 790 });
  await page.goto(
    "/models/assemblyai-llm-gateway/claude-haiku-5-5?panel=routes",
  );
  const eu = page.getByRole("group", { name: "eu", exact: true });
  const global = page.getByRole("group", { name: "global", exact: true });
  const tokens = global.getByRole("table", { name: "Text rates" });
  await expect(
    tokens.getByRole("row", { name: /Standard/ }).getByRole("cell"),
  ).toHaveText(["$0.10", "$0.50"]);
  await expect(
    tokens.getByRole("row", { name: /Context > 100,000/ }).getByRole("cell"),
  ).toHaveText(["$0.50", "$2.50"]);
  await expect(
    eu.getByRole("row", { name: /Context > 100,000/ }).getByRole("cell"),
  ).toHaveText(["$0.55", "$2.75"]);
  const show = global.getByRole("button", { name: "Cache rates" });
  await show.press("Enter");
  const cache = global.getByRole("table", { name: "Text cache rates" });
  await expect(
    cache.getByRole("row", { name: /Standard/ }).getByRole("cell"),
  ).toHaveText(["$0.01", "$0.125", "$0.20"]);
  await expect(eu.getByRole("table", { name: "Text rates" })).toBeVisible();
  await expect(page).toHaveURL(/charges_route_global=cache/);
  expect(
    await page.locator("html").evaluate((el) => el.scrollWidth),
  ).toBeLessThanOrEqual(320);
  await page.goBack();
  await expect(tokens).toBeVisible();
  await page.goForward();
  await expect(cache).toBeVisible();
  await expect(global.getByText("Official")).toBeVisible();
});
