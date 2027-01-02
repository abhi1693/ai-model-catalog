import { expect, test } from "./fixtures";
import { getChangesRss, getListChangesUrl } from "../src/api/catalog";

test("scan each model once per refresh, search, and inspect price history on mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto("/");
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Changes" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Catalog changes" }),
  ).toBeVisible();
  const listing = page.getByRole("link", {
    name: "OpenAI GPT OSS cerebras/gpt-oss-120b",
    exact: true,
  });
  await expect(listing).toHaveCount(1);
  await expect(page.getByRole("main")).toContainText("Input $0.50 → $0.35");
  await page.getByRole("combobox", { name: "Change type" }).click();
  await page.getByRole("option", { name: "Limits" }).click();
  await expect(page.getByText("No changes match these filters.")).toBeVisible();
  await page.getByRole("combobox", { name: "Change type" }).click();
  await page.getByRole("option", { name: "Pricing", exact: true }).click();
  await page.getByRole("combobox", { name: "Provider" }).click();
  await page.getByRole("searchbox", { name: "Search providers" }).fill("cere");
  await page.getByRole("option", { name: /cerebras/i }).click();
  const search = page.getByRole("searchbox", {
    name: "Search models or providers",
  });
  await search.fill("does-not-exist");
  await expect(page.getByText("No changes match these filters.")).toBeVisible();
  await search.fill("OSS");
  await expect(page.getByRole("main")).toContainText("Input $0.50 → $0.35");
  await expect(
    page.getByRole("link", { name: "Changes JSON" }),
  ).toHaveAttribute("href", /provider=cerebras/);
  await expect(
    page.getByRole("link", { name: "Changes JSON" }),
  ).toHaveAttribute("target", "_blank");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
  await page.reload();
  await expect(search).toHaveValue("OSS");
  await listing.click();
  await page.getByRole("button", { name: "Price history" }).click();
  const history = page.getByRole("region", { name: "Price history" });
  await expect(history.getByText("Latest", { exact: true })).toBeVisible();
  const rates = history.getByRole("table", { name: /USD per 1M tokens/ });
  await expect(rates.getByRole("columnheader")).toHaveText([
    "USD per 1M tokens",
    "Previous",
    "New",
    "Change",
  ]);
  await expect(
    rates.getByRole("row", { name: /Input/ }).getByRole("cell"),
  ).toHaveText(["$0.50", "$0.35", "−30%"]);
  await expect(history.getByText("Models.dev comparison")).toBeVisible();
  await expect(
    history.getByRole("button", { name: /other changes?/i }),
  ).toHaveCount(0);
  expect(await history.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(
    0,
  );
});

test("copy a filtered RSS subscription and retry unavailable results", async ({
  page,
  context,
  request,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/changes");
  const link = page.getByRole("link", { name: "RSS feed", exact: true });
  await expect(link).toBeVisible();
  await expect(
    page.locator('head link[rel="alternate"][type="application/rss+xml"]'),
  ).toHaveAttribute("href", /changes\.rss/);
  await expect(
    page.getByRole("button", { name: /watch changes/i }),
  ).toHaveCount(0);
  await page.getByRole("searchbox").fill("gpt-oss");
  await expect(link).toHaveAttribute("href", /q=gpt-oss/);
  await page.getByRole("button", { name: "Copy RSS feed URL" }).click();
  const url = await page.evaluate(() => navigator.clipboard.readText());
  expect(url).toBe(await link.getAttribute("href"));
  const feed = await request.get(url);
  expect(feed.status()).toEqual(200);
  expect(feed.headers()["content-type"]).toContain("application/rss+xml");
  expect(await feed.text()).toContain("gpt-oss-120b");
  const changes = "**" + getListChangesUrl({}).split("?")[0] + "?**";
  await page.route(changes, (route) =>
    route.fulfill({
      status: 503,
      json: { detail: "Change history unavailable" },
    }),
  );
  await page.getByRole("combobox", { name: "Change type" }).click();
  await page.getByRole("option", { name: "Availability" }).click();
  await expect(page.getByText("Could not load changes.")).toBeVisible();
  await page.unroute(changes);
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText("No changes match these filters.")).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(
    page.getByRole("link", {
      name: "OpenAI GPT OSS cerebras/gpt-oss-120b",
      exact: true,
    }),
  ).toBeVisible();
});

test("the generated RSS client returns XML and propagates API validation failures", async () => {
  const xml = await getChangesRss({ provider: "cerebras" });
  expect(xml).toContain("<rss");
  expect(xml).toContain("gpt-oss-120b");
  await expect(getChangesRss({ q: "x".repeat(257) })).rejects.toMatchObject({
    status: 422,
  });
});

test("a feed deep link shows its exact model and date filters and ignores blank search text", async ({
  page,
}) => {
  const options = {
    provider: "cerebras",
    upstream_id: "gpt-oss-120b",
    since: "2025-04-01T00:00:00Z",
  };
  const query = new URL(getListChangesUrl(options), "https://example.org")
    .search;
  await page.goto("/changes" + query);
  const filters = page.getByRole("group", { name: "Change filters" });
  await expect(
    filters.getByRole("button", { name: "Remove model filter gpt-oss-120b" }),
  ).toBeVisible();
  await expect(
    filters.getByRole("button", { name: /Remove start date/ }),
  ).toContainText("Apr 1, 2025");
  const search = page.getByRole("searchbox", {
    name: "Search models or providers",
  });
  await search.fill("   ");
  await expect(
    page.getByRole("link", { name: "RSS feed", exact: true }),
  ).not.toHaveAttribute("href", /q=/);
  await expect(
    page.getByRole("link", {
      name: "OpenAI GPT OSS cerebras/gpt-oss-120b",
      exact: true,
    }),
  ).toBeVisible();
  await filters
    .getByRole("button", { name: "Remove model filter gpt-oss-120b" })
    .click();
  await expect(
    page.getByRole("link", { name: "RSS feed", exact: true }),
  ).not.toHaveAttribute("href", /upstream_id/);
  await filters.getByRole("button", { name: /Remove start date/ }).click();
  await expect(
    page.getByRole("link", { name: "RSS feed", exact: true }),
  ).not.toHaveAttribute("href", /since/);
  await filters.getByRole("button", { name: "Clear filters" }).click();
  await expect(search).toHaveValue("");
});

test("change cursors keep the filter, focus and matching model across pages", async ({
  page,
}) => {
  await page.goto("/changes?provider=openrouter&kind=price");
  const updates = page.getByRole("link", {
    name: /^(Router 0 openrouter\/test\/model-0|test\/model-0 openrouter)$/,
  });
  await expect(updates).toHaveCount(20);
  await expect(updates.first()).toContainText("Router 0");
  await expect(
    updates.nth(1).getByText("openrouter", { exact: true }),
  ).toBeVisible();
  await expect(
    updates.nth(1).getByText("test/model-0", { exact: true }),
  ).toHaveCount(1);
  const first = page.getByRole("listitem").filter({ has: updates }).first();
  await first.getByRole("button", { name: /Show \d+ more/ }).click();
  await expect(first).toContainText("Unpriced");
  await first.getByRole("button", { name: "Show less" }).click();
  const rss = page.getByRole("link", { name: "RSS feed", exact: true });
  const subscription = await rss.getAttribute("href");
  if (!subscription) throw new Error("Expected a filtered RSS URL");
  await page.getByRole("button", { name: "Older changes" }).click();
  await expect(
    page.getByRole("heading", { name: "Catalog changes" }),
  ).toBeFocused();
  await expect(updates).toHaveCount(3);
  await expect(rss).toHaveAttribute("href", subscription);
  await expect(
    page.getByRole("link", { name: "Changes JSON" }),
  ).toHaveAttribute("href", /before=/);
  await page.getByRole("button", { name: "Newer changes" }).click();
  await expect(updates).toHaveCount(20);
  await page.getByRole("combobox", { name: "Change type" }).click();
  await page.getByRole("option", { name: "All changes" }).click();
  await expect(rss).not.toHaveAttribute("href", /kind=/);
  await page.getByRole("combobox", { name: "Provider" }).click();
  await page.getByRole("option", { name: "All providers" }).click();
  await expect(rss).not.toHaveAttribute("href", /provider=/);
  await expect(
    page.getByRole("link", {
      name: "OpenAI GPT OSS cerebras/gpt-oss-120b",
      exact: true,
    }),
  ).toBeVisible();
});

test("model price history pages forward and back through verified rates", async ({
  page,
}) => {
  await page.goto("/models/openrouter/test/model-0");
  await page.getByRole("button", { name: "Price history" }).click();
  const history = page.getByRole("region", { name: "Price history" });
  await expect(history).toContainText("Unpriced");
  await expect(history.getByText("Price source")).toBeVisible();
  await expect(history.getByText("Outputs", { exact: true })).toBeVisible();
  await history.getByRole("button", { name: "Older changes" }).click();
  await expect(history).not.toContainText("Unpriced");
  await expect(history.getByText("Price source")).toHaveCount(0);
  await expect(history).toBeFocused();
  await expect(history.getByText("Latest", { exact: true })).toHaveCount(0);
  await expect(history.getByText(/Latest change/)).toBeVisible();
  await history.getByRole("button", { name: "Newer changes" }).click();
  await expect(history).toContainText("Unpriced");
  await expect(history.getByText("Price source")).toBeVisible();
});

test("the changes feed names each route and compares its changed charges", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 720 });
  await page.goto("/changes?provider=huggingface&kind=price");
  const listing = page.getByRole("listitem").filter({
    has: page.getByRole("link", { name: /sample\/rapid/ }),
  });
  await expect(listing).toContainText(
    "cloud route · Input $2.00 → $1.00 per 1M tokens",
  );
  await expect(listing).toContainText(
    "nano route · Input $0.000000000123456 → $0.000000000246912 per 1M tokens",
  );
  await expect(listing).not.toContainText(/Updated|Output/);
  expect(await listing.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(
    0,
  );
});

test("a route update shows the actual price change without repeating unchanged charges", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 720 });
  await page.goto("/models/huggingface/sample/rapid");
  await page.getByRole("button", { name: "Price history" }).press("Enter");
  const history = page.getByRole("region", { name: "Price history" });
  await expect(history.getByText("cloud route")).toBeVisible();
  await expect(history.getByText("Updated", { exact: true })).toHaveCount(0);
  const rates = history.getByRole("table", {
    name: /cloud route.*USD per 1M tokens/,
  });
  await expect(rates.getByRole("rowheader")).toHaveText(["Input"]);
  await expect(rates.getByRole("cell")).toHaveText(["$2.00", "$1.00", "−50%"]);
  const precise = history.getByRole("group", { name: "nano route" });
  for (const amount of ["$0.000000000123456", "$0.000000000246912", "+100%"]) {
    const value = precise.getByText(amount, { exact: true });
    await expect(value).toBeVisible();
    expect(
      await value.evaluate((el) => {
        const range = document.createRange();
        range.selectNodeContents(el);
        return new Set(Array.from(range.getClientRects(), (rect) => rect.top))
          .size;
      }),
    ).toBe(1);
  }
  expect(await history.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(
    0,
  );
});
