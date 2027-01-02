import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures";
import { getGetModelUrl, getListChangesUrl } from "../src/api/catalog";
import { chooseOption } from "./choices";

test("model pages restore sorting, repeated filters and a full search edit from history", async ({
  page,
}) => {
  await page.goto("/?capability=tools&capability=vision&priced=true");
  const search = page.getByRole("searchbox");
  await expect(
    page.getByRole("button", { name: "Remove Tools" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Remove Vision" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Remove With pricing" }),
  ).toBeVisible();
  const input = page.getByRole("button", { name: "Input", exact: true });
  await input.click();
  await expect(
    page.getByRole("columnheader", { name: "Input" }),
  ).toHaveAttribute("aria-sort", "ascending");
  const sorted = page.url();
  expect(new URL(sorted).searchParams.getAll("capability")).toEqual([
    "tools",
    "vision",
  ]);
  expect(new URL(sorted).searchParams.get("sort")).toBe("Input");
  await search.pressSequentially("gpt");
  await expect(search).toHaveValue("gpt");
  expect(new URL(page.url()).searchParams.get("q")).toBe("gpt");
  await page.goBack();
  await expect(page).toHaveURL(sorted);
  await expect(search).toHaveValue("");
  await page.goForward();
  await expect(search).toHaveValue("gpt");
  await page.reload();
  await expect(search).toHaveValue("gpt");
  await expect(
    page.getByRole("button", { name: "Remove Vision" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page).toHaveURL(/\/?\?sort=Input$/);
  await page.goBack();
  await expect(search).toHaveValue("gpt");
});

test("browse pagination, direct loads and navigation back to a provider keep the same results", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(page).toHaveURL(/offset=20/);
  const previous = page.getByRole("button", { name: "Previous page" });
  await expect(previous).toBeEnabled();
  const row = page.getByRole("row").nth(1);
  const name = await row.getByRole("button").first().innerText();
  await page.reload();
  await expect(previous).toBeEnabled();
  await expect(row).toContainText(name);
  await page.getByRole("searchbox").fill("inkling");
  await expect(page).not.toHaveURL(/offset=/);
  await page.goBack();
  await expect(row).toContainText(name);
  await page
    .getByRole("link", { name: "Providers", exact: true })
    .first()
    .click();
  const directory = page.getByRole("searchbox", { name: "Search providers" });
  await directory.fill("cereb");
  await expect(page).toHaveURL(/providers\?q=cereb/);
  await page.getByRole("link", { name: /Cerebras/ }).click();
  await expect(
    page.getByRole("heading", { name: "Cerebras", level: 1 }),
  ).toBeVisible();
  await page.goBack();
  await expect(directory).toHaveValue("cereb");
  await expect(page.getByRole("link", { name: /OpenRouter/ })).toHaveCount(0);
});

test("server renders URL filters within the selected provider and ignores invalid options", async ({
  browser,
  baseURL,
}) => {
  const page = await browser.newPage({ baseURL, javaScriptEnabled: false });
  try {
    await page.goto(
      "/providers/cerebras?provider=openrouter&q=inkling&status=invalid&offset=-1&min_context=bad",
    );
    await expect(
      page.getByRole("heading", { name: "Cerebras", level: 1 }),
    ).toBeVisible();
    await expect(page.getByRole("searchbox")).toHaveValue("inkling");
    await expect(page.getByRole("row")).toHaveCount(2);
    await expect(page.getByRole("row").nth(1)).toContainText("Inkling");
    await page.goto("/providers/cerebras?q=absent");
    await expect(page.getByText("No matching models")).toBeVisible();
    await page.goto("/deprecations?q=gpt-4o");
    await expect(page.getByRole("searchbox")).toHaveValue("gpt-4o");
    await expect(page.getByRole("row").nth(1)).toContainText("gpt-4o");
  } finally {
    await page.close();
  }
});

test("Changes older, newer and filtered pages survive Back, Forward and reload without changing RSS", async ({
  page,
}) => {
  await page.goto("/changes?provider=openrouter&kind=price");
  const rss = page.getByRole("link", { name: "RSS feed", exact: true });
  const first = page.url();
  await page.getByRole("button", { name: "Older changes" }).click();
  await expect(page).toHaveURL(/before=\d+/);
  const second = page.url();
  await expect(rss).not.toHaveAttribute("href", /before=/);
  await page.goBack();
  await expect(page).toHaveURL(first);
  await expect(page.getByRole("button", { name: "Newer changes" })).toHaveCount(
    0,
  );
  await page.goForward();
  await expect(page).toHaveURL(second);
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Newer changes" }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", {
      name: /^(Router 0 openrouter\/test\/model-0|test\/model-0 openrouter)$/,
    }),
  ).toHaveCount(3);
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page).toHaveURL(/\/changes$/);
  await page.goBack();
  await expect(page.getByRole("combobox", { name: "Provider" })).toContainText(
    "openrouter",
  );
  await expect(
    page.getByRole("combobox", { name: "Change type" }),
  ).toContainText("Pricing");
  await expect(
    page.getByRole("button", { name: "Newer changes" }),
  ).toBeVisible();
});

test("price history and its cursors work from the initial HTML without scripts", async ({
  browser,
  baseURL,
}) => {
  const page = await browser.newPage({ baseURL, javaScriptEnabled: false });
  try {
    await page.goto("/models/openrouter/test/model-0?panel=history");
    const history = page.getByRole("region", { name: "Price history" });
    await expect(history).toContainText("Unpriced");
    await expect(history.getByText("Price source")).toBeVisible();
    await history.getByRole("button", { name: "Older changes" }).click();
    await expect(page).toHaveURL(/before=\d+/);
    await expect(history.getByText(/Latest change/)).toBeVisible();
    await expect(history).not.toContainText("Unpriced");
    await history.getByRole("button", { name: "Newer changes" }).click();
    await expect(page).toHaveURL(/after=\d+/);
    await expect(history).toContainText("Unpriced");
  } finally {
    await page.close();
  }
});

test("model price history supports deep links and restores the previous set of rates", async ({
  page,
}) => {
  await page.goto("/models/openrouter/test/model-0");
  const toggle = page.getByRole("button", { name: "Price history" });
  await toggle.click();
  const history = page.getByRole("region", { name: "Price history" });
  await history.getByRole("button", { name: "Older changes" }).click();
  await expect(page).toHaveURL(/before=\d+/);
  await expect(history.getByText(/Latest change/)).toBeVisible();
  await page.goBack();
  await expect(history).toContainText("Unpriced");
  await page.goForward();
  await expect(history.getByText(/Latest change/)).toBeVisible();
  const requests: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname === getListChangesUrl())
      requests.push(request.url());
  });
  await page.reload();
  await expect(history.getByText(/Latest change/)).toBeVisible();
  await toggle.click();
  await expect(page).not.toHaveURL(/before=|panel=/);
  expect(requests).toEqual([]);
});

test("advanced filters, a listing dialog, and a cross-page comparison are restorable", async ({
  page,
  baseURL,
}) => {
  await page.goto("/?q=inkling");
  const more = page.getByRole("button", { name: "More filters" });
  await more.click();
  await expect(page).toHaveURL(/filters=more/);
  await page.reload();
  await expect(more).toHaveAttribute("aria-expanded", "true");
  await page
    .getByRole("row")
    .nth(1)
    .getByRole("button", { name: "Add to comparison" })
    .click();
  await page
    .getByRole("searchbox", { name: "Search models or providers" })
    .fill("openai/gpt-6.2-sol");
  const row = page
    .getByRole("row")
    .filter({ has: page.locator('a[href="/models/openai/gpt-6.2-sol"]') });
  await row.getByRole("button", { name: "Add to comparison" }).click();
  const comparison = page.getByRole("button", { name: "Compare 2 models" });
  await comparison.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Compare models");
  expect(new URL(page.url()).searchParams.getAll("compare")).toHaveLength(2);
  await page.reload();
  await expect(dialog).toContainText("Compare models");
  await expect(page.locator("link[rel=canonical]")).toHaveAttribute(
    "href",
    baseURL + "/",
  );
  await page.goBack();
  await expect(dialog).toHaveCount(0);
  await expect(comparison).toBeEnabled();
  await page.goForward();
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Close comparison" }).click();
  await row.getByRole("button").first().click();
  await expect(dialog).toContainText("Full specs");
  expect(new URL(page.url()).searchParams.get("model")).toBe(
    "openai/gpt-6.2-sol",
  );
  await page.reload();
  await expect(dialog).toContainText("Full specs");
  await page.goBack();
  await expect(dialog).toHaveCount(0);
  await expect(comparison).toBeEnabled();
});

test("pricing tabs and panels preserve one another and restore on model pages", async ({
  page,
  baseURL,
}) => {
  const path = "/models/openai/gpt-6.2-astra";
  await page.goto(path);
  const large = page
    .getByRole("group", { name: "Prompt size" })
    .getByRole("button", { name: /Over 272,000/ });
  const cache = page.getByRole("button", { name: "Cache rates" });
  await large.click();
  await cache.click();
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await expect(page).toHaveURL(/panel=estimate/);
  await page.getByRole("button", { name: "Price history" }).click();
  await expect(page).toHaveURL(/panel=history/);
  await page.goBack();
  await expect(page.getByRole("button", { name: "Calculate" })).toBeVisible();
  await page.reload();
  await expect(large).toHaveAttribute("aria-pressed", "true");
  await expect(cache).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("button", { name: "Calculate" })).toBeVisible();
  await expect(page.locator("link[rel=canonical]")).toHaveAttribute(
    "href",
    baseURL + path,
  );
  await page.goBack();
  await expect(page.getByRole("button", { name: "Calculate" })).toBeHidden();
  await page.goBack();
  await expect(page).toHaveURL(baseURL + path + "?band=1");
  await expect(cache).toHaveAttribute("aria-pressed", "false");
  await expect(large).toHaveAttribute("aria-pressed", "true");
});

test("every public HTML route has a single stable canonical and social URL, even with view parameters", async ({
  request,
  baseURL,
}) => {
  for (const path of [
    "/",
    "/providers",
    "/providers/cerebras",
    "/deprecations",
    "/changes",
    "/models/openrouter/test/model%253Abatch",
    "/legal/terms",
    "/legal/privacy",
    "/legal/cookies",
  ]) {
    const response = await request.get(
      path + "?q=sample&panel=history&offset=20",
      { headers: { "user-agent": "Twitterbot" } },
    );
    expect(response.status(), path).toBe(200);
    const head = (await response.text()).split("</head>")[0];
    expect(head.match(/<link rel="canonical" href="[^"]+"/g), path).toEqual([
      '<link rel="canonical" href="' + baseURL + path + '"',
    ]);
    expect(head, path).toContain(
      'property="og:url" content="' + baseURL + path + '"',
    );
  }
});

test("public calculator options restore without publishing typed quantities or auto-running an estimate", async ({
  page,
}) => {
  await page.goto("/models/huggingface/sample/rapid");
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await chooseOption(page, "Route", "cloud");
  await page.getByLabel("Uncached input tokens").fill("133797");
  expect(page.url()).not.toContain("133797");
  await page.reload();
  await expect(page.getByRole("combobox", { name: "Route" })).toHaveText(
    "cloud",
  );
  await page.goBack();
  await expect(page.getByRole("combobox", { name: "Route" })).not.toHaveText(
    "cloud",
  );
  await page.goForward();
  await expect(page.getByRole("combobox", { name: "Route" })).toHaveText(
    "cloud",
  );
  await page.goto("/models/openai/example-a");
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await page.getByLabel("Batch processing").check();
  await page.getByRole("button", { name: "Cache and usage" }).click();
  await chooseOption(page, "Cache duration", "12h");
  await page.reload();
  await expect(page.getByLabel("Batch processing")).toBeChecked();
  await expect(
    page.getByRole("combobox", { name: "Cache duration" }),
  ).toHaveText("12h");
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toHaveCount(0);
});

test("expanding a server-rendered change keeps keyboard focus without refetching the page", async ({
  page,
}) => {
  const delayed = Promise.withResolvers<void>();
  const requests: string[] = [];
  await page.route("**" + getListChangesUrl() + "?**", async (route) => {
    requests.push(route.request().url());
    await delayed.promise;
    await route.continue();
  });
  try {
    await page.goto("/changes?provider=openrouter&kind=price");
    const expand = page.getByRole("button", { name: /Show \d+ more/ }).first();
    await expand.press("Enter");
    await expect(page).toHaveURL(/expanded=/);
    const less = page.getByRole("button", { name: "Show less" });
    await expect(less).toBeFocused();
    await less.press("Space");
    await expect(expand).toBeFocused();
    await expect(page).not.toHaveURL(/expanded=/);
    expect(requests).toEqual([]);
  } finally {
    delayed.resolve();
  }
});

test("expanded change entries belong to their own page", async ({ page }) => {
  await page.goto("/changes?provider=openrouter&kind=price");
  const expand = page.getByRole("button", { name: /Show \d+ more/ }).first();
  await expand.click();
  await expect(page).toHaveURL(/expanded=/);
  await page.reload();
  await expect(page.getByRole("button", { name: "Show less" })).toBeVisible();
  await page.getByRole("button", { name: "Older changes" }).click();
  await expect(page).not.toHaveURL(/expanded=/);
  await page.goBack();
  await expect(page.getByRole("button", { name: "Show less" })).toBeVisible();
});

test("the shared navigation fits at the minimum viewport on direct page loads", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 740 });
  for (const path of [
    "/changes",
    "/providers",
    "/models/openrouter/test/model-0",
    "/legal/privacy",
    "/deprecations",
    "/providers/cerebras",
    "/",
  ]) {
    await page.goto(path);
    await expect(
      page.getByRole("navigation").getByRole("link", { name: "Changes" }),
    ).toBeInViewport({ ratio: 1 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
      path,
    ).toBe(true);
  }
});

test("modern bundle keeps URL validation on browsers without URL.canParse", async ({
  page,
}) => {
  await page.addInitScript(() => {
    Reflect.deleteProperty(URL, "canParse");
  });
  await page.goto("/");
  await page.getByRole("button", { name: "More filters" }).click();
  await expect(
    page.getByRole("button", { name: "More filters" }),
  ).toHaveAttribute("aria-expanded", "true");
  expect(
    await page.evaluate(() => [
      URL.canParse("relative", "https://example.org"),
      URL.canParse("not a url"),
    ]),
  ).toEqual([true, false]);
});

test("an unavailable selection can be removed without losing a slower model", async ({
  page,
}) => {
  const lookup = getGetModelUrl({
    provider: "cerebras",
    upstream_id: "inkling-2-small",
  });
  const delayed = Promise.withResolvers<void>();
  await page.route("**" + lookup, async (route) => {
    await delayed.promise;
    await route.continue();
  });
  const keep = "cerebras/inkling-2-small";
  const query = new URLSearchParams({ q: "router", ref: "shared" });
  for (const value of [keep, keep, "missing/gone"])
    query.append("compare", value);
  const remove = page.getByRole("button", {
    name: "Remove unavailable models",
  });
  const add = page.getByRole("button", { name: "Add to comparison" }).first();
  try {
    const started = page.waitForRequest("**" + lookup);
    const missing = page.waitForResponse(
      "**" + getGetModelUrl({ provider: "missing", upstream_id: "gone" }),
    );
    await page.goto("/?" + query);
    await started;
    expect((await missing).status()).toBe(404);
    await expect(add).toBeDisabled();
    await expect(remove).toBeHidden();
  } finally {
    delayed.resolve();
  }
  await expect(remove).toBeInViewport();
  await remove.click();
  const current = new URL(page.url()).searchParams;
  expect(current.getAll("compare")).toEqual([keep]);
  expect(current.get("ref")).toBe("shared");
  await expect(add).toBeEnabled();
  const selected = page.getByRole("group", { name: "Selected models" });
  await expect(
    selected.getByRole("button", { name: "Compare 1 model" }),
  ).toBeDisabled();
  await selected.getByRole("button", { name: "Clear comparison" }).click();
  await expect(selected).toBeHidden();
  await page.goBack();
  await expect(selected).toContainText("Inkling 2 Small");
});

test("negative filters from a link can be removed and restored independently", async ({
  page,
}) => {
  await page.goto("/?priced=false&open_weights=false");
  const unpriced = page.getByRole("button", { name: "Remove Without pricing" });
  const closed = page.getByRole("button", {
    name: "Remove Without open weights",
  });
  await unpriced.click();
  await expect(page).toHaveURL(/\?open_weights=false$/);
  await expect(closed).toBeVisible();
  await closed.click();
  await expect(page).toHaveURL(/\/$/);
  await page.goBack();
  await expect(closed).toBeVisible();
  await expect(unpriced).toBeHidden();
  await page.goBack();
  await expect(unpriced).toBeVisible();
});

async function delayScripts(page: Page) {
  const scripts = Promise.withResolvers<void>();
  await page.route(/\/_next\/static\/.*\.js(\?.*)?$/, async (route) => {
    await scripts.promise;
    await route.continue();
  });
  return scripts.resolve;
}

test("opening price history before hydration keeps the panel and URL in sync", async ({
  page,
}) => {
  const resume = await delayScripts(page);
  const toggle = page.getByRole("button", { name: "Price history" });
  try {
    await page.goto("/models/openrouter/test/model-0", { waitUntil: "commit" });
    await toggle.click();
    await expect(
      page.getByRole("link", { name: "Model RSS feed" }),
    ).toBeVisible();
    await expect(toggle).not.toHaveAttribute("aria-expanded", "false");
  } finally {
    resume();
  }
  await expect(page).toHaveURL(/panel=history/);
  const history = page.getByRole("region", { name: "Price history" });
  await expect(history).toContainText("Unpriced");
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
});

test("switching away from a shared history link before hydration keeps the new panel", async ({
  page,
}) => {
  const resume = await delayScripts(page);
  const sources = page.getByRole("button", { name: /sources$/i });
  try {
    await page.goto("/models/cerebras/gpt-oss-120b?panel=history", {
      waitUntil: "commit",
    });
    await sources.click();
    await expect(
      page.getByRole("table", { name: "Price comparison" }),
    ).toBeVisible();
  } finally {
    resume();
  }
  await expect(page).toHaveURL(/panel=sources/);
  await expect(sources).toHaveAttribute("aria-expanded", "true");
  await expect(
    page.getByRole("region", { name: "Price history" }),
  ).toBeHidden();
  await page.goBack();
  await expect(page).toHaveURL(/\?panel=history$/);
  await expect(
    page.getByRole("region", { name: "Price history" }),
  ).toBeVisible();
  await page.goForward();
  await expect(page).toHaveURL(/\?panel=sources$/);
  await expect(
    page.getByRole("table", { name: "Price comparison" }),
  ).toBeVisible();
});

test("a switch from a linked estimate to history before scripts load creates one entry", async ({
  page,
}) => {
  const resume = await delayScripts(page);
  const editor = page.getByRole("form", { name: "Usage per request" });
  const history = page.getByRole("button", { name: "Price history" });
  const url = "/models/openai/example-a?ref=shared&panel=estimate";
  try {
    await page.goto(url, { waitUntil: "commit" });
    await expect(editor).toBeVisible();
    await history.press("Enter");
    await expect(editor).toBeHidden();
  } finally {
    resume();
  }
  await expect(page).toHaveURL(/\?ref=shared&panel=history$/);
  await expect(history).toHaveAttribute("aria-expanded", "true");
  await page.goBack();
  await expect(page).toHaveURL(url);
  await expect(editor).toBeVisible();
  await page.goForward();
  await expect(page).toHaveURL(/\?ref=shared&panel=history$/);
  await expect(
    page.getByRole("region", { name: "Price history" }),
  ).toContainText("No price changes observed");
});

test("a linked estimate keeps keyboard focus and early edits when scripts load", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 820 });
  const resume = await delayScripts(page);
  const calculate = page.getByRole("button", { name: "Calculate" });
  const input = page.getByLabel("Uncached input tokens");
  try {
    await page.goto("/models/cerebras/gpt-oss-120b?panel=estimate", {
      waitUntil: "commit",
    });
    await input.fill("2000");
    await page.getByLabel("Output tokens", { exact: true }).fill("400");
    await calculate.focus();
  } finally {
    resume();
  }
  await expect(
    page.getByRole("button", { name: "Execution time" }),
  ).toBeVisible();
  await expect(calculate).toBeFocused();
  await expect(input).toHaveValue("2000");
  await page.keyboard.press("Enter");
  const result = page.getByRole("region", { name: "Cost breakdown" });
  await expect(result).toContainText("$0.001");
  await expect(
    result.getByRole("group", { name: "Estimate price source" }),
  ).toContainText("Official");
});

test("an early route selection reaches the interactive estimate", async ({
  page,
}) => {
  const resume = await delayScripts(page);
  const calculate = page.getByRole("button", { name: "Calculate" });
  try {
    await page.goto("/models/huggingface/sample/rapid?panel=estimate", {
      waitUntil: "commit",
    });
    await page.getByRole("radio", { name: "cloud", exact: true }).check();
    await calculate.focus();
  } finally {
    resume();
  }
  await expect(page.getByRole("combobox", { name: "Route" })).toContainText(
    "cloud",
  );
  await expect(calculate).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("Estimated cost");
  expect(new URL(page.url()).searchParams.get("cost.route")).toBe("cloud");
});

test("early workload choices share one history entry and quantities stay private", async ({
  page,
}) => {
  const resume = await delayScripts(page);
  const batch = page.getByRole("checkbox", { name: "Batch processing" });
  const output = page.getByLabel("Output tokens", { exact: true });
  const path = "/models/openai/gpt-6.2-sol?panel=estimate";
  try {
    await page.goto(path, { waitUntil: "commit" });
    await page.getByRole("radio", { name: "regional", exact: true }).check();
    await batch.check();
    await output.clear();
    await page.getByLabel("Uncached input tokens").fill("13787");
  } finally {
    resume();
  }
  const region = page.getByRole("combobox", { name: "Region" });
  await expect(region).toHaveText("regional");
  await expect(batch).toBeChecked();
  await expect(output).toHaveValue("");
  const query = new URL(page.url()).searchParams;
  expect(query.get("cost.batch")).toBe("true");
  expect(query.get("cost.region")).toBe("regional");
  expect(page.url()).not.toContain("13787");
  await page.goBack();
  await expect(page).toHaveURL(path);
  await expect(batch).not.toBeChecked();
  await expect(region).toHaveText("Global");
});
