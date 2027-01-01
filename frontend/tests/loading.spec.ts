import { expect, test } from "./fixtures";
import {
  type Error as CatalogError,
  getBrowseCatalogUrl,
  getModel,
} from "../src/api/catalog";

test("idle pages recheck on the source refresh interval and retain results", async ({
  page,
}) => {
  // Keep every server-supplied price deadline beyond the 30-minute polling window.
  await page.clock.install({ time: Date.now() - 86_400_000 });
  let reads = 0;
  const url = "**" + getBrowseCatalogUrl();
  await page.route(url, async (route) => {
    reads++;
    await route.continue();
  });
  const initial = page.waitForResponse(url);
  await page.goto("/");
  await initial;
  const busy = page.getByRole("status", { name: "Loading models" });
  await expect(busy).toBeHidden();
  // Development Strict Mode can abort the first request during hydration.
  reads = 0;
  await page.clock.fastForward("29:00");
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(resolve)),
  );
  expect(reads).toBe(0);
  const background = page.waitForResponse(url);
  await page.clock.fastForward("01:01");
  await background;
  expect(reads).toBe(1);
  await expect(busy).toBeHidden();
  await expect(
    page.getByRole("button", { name: "Inkling 2 Small", exact: true }),
  ).toBeVisible();
});

for (const width of [390, 1440]) {
  test(
    "slow initial request reserves results without a manual reload at " + width,
    async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      await page.addInitScript(() => {
        let cls = 0;
        new PerformanceObserver((list) => {
          for (const entry of list.getEntries())
            if (
              "value" in entry &&
              typeof entry.value === "number" &&
              "hadRecentInput" in entry &&
              !entry.hadRecentInput
            )
              cls += entry.value;
          document.documentElement.dataset.cls = String(cls);
        }).observe({ type: "layout-shift", buffered: true });
      });
      let release!: () => void;
      const ready = new Promise<void>((resolve) => {
        release = resolve;
      });
      const url = "**" + getBrowseCatalogUrl();
      await page.route(url, async (route) => {
        await ready;
        await route.continue();
      });
      await page.goto("/", { waitUntil: "domcontentloaded" });
      const busy = page.getByRole("status", { name: "Loading models" });
      await expect(busy).toBeVisible();
      // SSR results are usable. A background check must never wash over them.
      await expect(
        page.getByRole("button", { name: "Inkling 2 Small", exact: true }),
      ).toBeVisible();
      expect(
        await busy.evaluate((el) => el.getBoundingClientRect().width),
      ).toBeLessThan(160);
      await page.waitForTimeout(550);
      release();
      await expect(busy).toBeHidden();
      await expect(
        page.getByRole("button", { name: "Inkling 2 Small", exact: true }),
      ).toBeVisible();
      await page.waitForTimeout(400);
      const cls = await page.evaluate(() =>
        Number(document.documentElement.dataset.cls ?? 0),
      );
      expect(cls).toBe(0);
      await expect(
        page.getByText(/^(Checked|Cached data) .* UTC$/),
      ).toBeVisible();
      await expect(
        page.getByRole("button", { name: /reload catalog/i }),
      ).toHaveCount(0);
    },
  );
}

test("provider cards and header stay in place while the full catalog loads", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  let release!: () => void;
  const ready = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**" + getBrowseCatalogUrl() + "**", async (route) => {
    await ready;
    await route.continue();
  });
  await page.goto("/providers", { waitUntil: "domcontentloaded" });
  const busy = page.getByRole("status", { name: "Loading providers" });
  await expect(busy).toBeVisible();
  const card = page.getByRole("link", { name: /Cerebras/ });
  const before = await card.boundingBox();
  await expect(
    page.getByRole("button", { name: "Reload catalog" }),
  ).toHaveCount(0);
  expect(
    await busy.evaluate(
      (element) => element.getAnimations({ subtree: true }).length,
    ),
  ).toBe(0);
  release();
  await expect(busy).toBeHidden();
  await expect(
    page.getByRole("button", { name: "Reload catalog" }),
  ).toHaveCount(0);
  expect(await card.boundingBox()).toEqual(before);
});

test("a delayed catalog doesn't report false empty results while filtering", async ({
  page,
}) => {
  let release!: () => void;
  const ready = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**" + getBrowseCatalogUrl() + "**", async (route) => {
    await ready;
    await route.continue();
  });
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await page.getByRole("searchbox").fill("gpt-6.2-sol");
  const busy = page.getByRole("status", { name: "Loading models" });
  await expect(busy).toBeVisible();
  await expect(page.getByText("No matching models")).toHaveCount(0);
  const results = page.getByRole("table", { name: "Model offerings" });
  await expect(results).toHaveAttribute("aria-busy", "true");
  await expect(
    page.getByRole("combobox", { name: "Provider", exact: true }),
  ).toBeEnabled();
  // Each animation must stay inside the missing value, including in reduced viewport cards.
  const bounds = await results.evaluate((table) =>
    table.getAnimations({ subtree: true }).flatMap((animation) => {
      const element =
        animation.effect instanceof KeyframeEffect && animation.effect.target;
      return element instanceof Element
        ? [element.getBoundingClientRect().height]
        : [];
    }),
  );
  expect(bounds.length).toBeGreaterThan(5);
  expect(Math.max(...bounds)).toBeLessThan(36);
  expect(
    await page
      .getByRole("group", { name: "Filter models" })
      .evaluate((el) => el.getAnimations({ subtree: true }).length),
  ).toBe(0);
  release();
  await expect(busy).toBeHidden();
  await expect(
    page
      .getByRole("row")
      .filter({ has: page.getByText("OpenAI", { exact: true }) })
      .getByRole("button", { name: "GPT-6.2 Sol", exact: true }),
  ).toBeVisible();
});

test("the model page rechecks a scheduled rate at expiry and keeps an open form", async ({
  page,
}) => {
  const data = await getModel({
    provider: "deepseek",
    upstream_id: "sample-flash",
  });
  const expiry = Date.parse(data.models[0].valid_until ?? "");
  expect(Number.isFinite(expiry)).toBe(true);
  await page.clock.install({ time: expiry - 60_000 });
  const path = "/models/deepseek/sample-flash";
  await page.goto(path);
  await page.getByRole("button", { name: "Estimate cost" }).click();
  const input = page.getByLabel("Uncached input tokens", { exact: true });
  await input.fill("1234");
  const updates: string[] = [];
  page.on("request", (req) => {
    if (new URL(req.url()).pathname === path && req.headers().rsc === "1")
      updates.push(req.url());
  });
  await page.clock.fastForward(45_000);
  expect(updates).toHaveLength(0);
  await page.clock.fastForward(16_000);
  await expect.poll(() => updates.length, { timeout: 5000 }).toBe(1);
  await expect(input).toHaveValue("1234");
});

test("a throttled search keeps the filter and waits for a manual retry", async ({
  page,
}) => {
  await page.clock.install();
  await page.goto("/");
  const search = page.getByRole("searchbox");
  const query = "**" + getBrowseCatalogUrl({ q: "inkling" });
  let attempts = 0;
  await page.route(query, async (route) => {
    attempts++;
    if (attempts > 1) return route.continue();
    await route.fulfill({
      status: 429,
      headers: {
        "retry-after": "6",
        "access-control-expose-headers": "Retry-After",
      },
      json: { detail: "Too many requests" } satisfies CatalogError,
    });
  });
  await search.fill("inkling");
  const alert = page
    .getByRole("alert")
    .filter({ hasText: "Too many requests" });
  await expect(alert).toContainText("6 seconds");
  await expect(page.getByText("0 models", { exact: true })).toHaveCount(0);
  await expect(search).toHaveValue("inkling");
  const retry = alert.getByRole("button", { name: "Retry" });
  await expect(retry).toBeDisabled();
  await page.clock.fastForward(6000);
  await expect(retry).toBeEnabled();
  expect(attempts).toBe(1);
  await retry.focus();
  await page.keyboard.press("Enter");
  await expect(alert).toBeHidden();
  await expect(search).toHaveValue("inkling");
  await expect(
    page
      .getByRole("row")
      .filter({ hasText: "Cerebras" })
      .getByRole("button", { name: "Inkling 2 Small", exact: true }),
  ).toBeVisible();
  expect(attempts).toBe(2);
});
