import { apiOrigin } from "./api";
import { expect, test } from "./fixtures";
import { getGetProviderUrl, getProviders } from "../src/api/catalog";

test("the local provider icons cover the directory and fit the picker and model results", async ({
  page,
}) => {
  const providers = await getProviders();
  await page.goto("/providers");
  const alpha = page.getByRole("link", { name: /Cerebras/ });
  await expect(alpha.locator("img")).toBeVisible();
  const links = page.locator("main a[href^='/providers/']");
  await expect(links).toHaveCount(providers.length);
  for (const name of [
    /Amazon Polly/,
    /AssemblyAI LLM Gateway/,
    /OpenInfer/,
    /Perplexity Orchestrator/,
    /Voyage AI/,
  ]) {
    const provider = page.getByRole("link", { name });
    await provider.scrollIntoViewIfNeeded();
    const icon = provider.locator("img");
    await expect(icon).toBeVisible();
    await expect
      .poll(() =>
        icon.evaluate(
          (image) =>
            image instanceof HTMLImageElement && image.naturalWidth > 0,
        ),
      )
      .toBe(true);
  }
  expect(
    await links.evaluateAll((nodes) =>
      nodes.every((node) => {
        const icon = node.querySelector("img");
        if (!icon) return false;
        const url = new URL(icon.src);
        return (
          url.origin === location.origin &&
          /^\/(logos|_next\/static\/media)\/[^/]+\.svg$/.test(url.pathname)
        );
      }),
    ),
  ).toBe(true);
  await page.getByRole("link", { name: "Models", exact: true }).click();
  await page.getByRole("combobox", { name: "Provider", exact: true }).click();
  await page.getByPlaceholder("Search providers…").fill("Cerebras");
  const option = page.getByRole("option", { name: "Cerebras" });
  await expect(option.locator("img")).toBeVisible();
  await option.click();
  const icon = page
    .getByRole("row")
    .filter({ hasText: "Inkling 2 Small" })
    .locator("img")
    .first();
  expect(
    await icon.evaluate(
      (node) => node instanceof HTMLImageElement && node.naturalWidth > 0,
    ),
  ).toBe(true);
});

test("the provider page describes the host and keeps searches scoped when cleared", async ({
  page,
}) => {
  await page.goto("/providers");
  await page.getByRole("link", { name: /Cerebras/ }).click();
  await expect(page).toHaveURL(/\/providers\/cerebras$/);
  await expect(
    page.getByRole("heading", { name: "Cerebras", exact: true, level: 1 }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Documentation" }),
  ).toHaveAttribute("href", /^https:\/\/inference-docs\.cerebras\.ai/);
  await expect(
    page.getByRole("link", { name: "Provider JSON" }),
  ).toHaveAttribute("href", apiOrigin + getGetProviderUrl("cerebras"));
  await expect(
    page.getByText("CEREBRAS_API_KEY", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("chat-completions", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("combobox", { name: "Provider", exact: true }),
  ).toHaveCount(0);
  await page.getByRole("searchbox").fill("no-such-offer");
  await expect(page.getByText("No matching models")).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(
    page.getByRole("button", { name: "Inkling 2 Small", exact: true }),
  ).toBeVisible();
  await expect(
    page.locator('main .model-link:not([href^="/models/cerebras/"])'),
  ).toHaveCount(0);
  await page.setViewportSize({ width: 320, height: 740 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
  expect((await page.goto("/providers/does-not-exist"))?.status()).toBe(404);
});

test("provider marks have color even where upstream only ships monochrome artwork", async ({
  page,
}) => {
  await page.goto("/providers");
  for (const name of [
    /^OpenAI \d/,
    /^Cerebras \d/,
    /^TypeSafe \d/,
    /^Google \d/,
  ]) {
    const icon = page.getByRole("link", { name }).locator("img");
    await icon.scrollIntoViewIfNeeded();
    const color = await icon.evaluate(async (node) => {
      if (!(node instanceof HTMLImageElement)) return false;
      await node.decode();
      const surface = document.createElement("canvas");
      surface.width = surface.height = 40;
      const ctx = surface.getContext("2d")!;
      ctx.filter = getComputedStyle(node).filter;
      ctx.drawImage(node, 0, 0, 40, 40);
      const data = ctx.getImageData(0, 0, 40, 40).data;
      for (let i = 0; i < data.length; i += 4) {
        const rgb = [data[i], data[i + 1], data[i + 2]];
        if (data[i + 3] > 100 && Math.max(...rgb) - Math.min(...rgb) > 35)
          return true;
      }
      return false;
    });
    expect(color, String(name)).toBe(true);
  }
});

test("the directory filters by provider ID, recovers from no matches and opens a dedicated profile", async ({
  page,
}) => {
  await page.goto("/providers");
  const search = page.getByRole("searchbox", { name: "Search providers" });
  await search.fill("no-such-provider-123");
  await expect(page.getByText("No matching providers")).toBeVisible();
  await search.fill("fireworks-ai");
  const result = page.getByRole("link", { name: /Fireworks AI/ });
  await expect(result).toBeVisible();
  await result.click();
  await expect(
    page.getByRole("heading", { name: "Fireworks AI", level: 1 }),
  ).toBeVisible();
  await expect(
    page.getByRole("navigation").getByRole("link", { name: "Providers" }),
  ).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("button", { name: "Clear filters" })).toHaveCount(
    0,
  );
});

test("a missing mark still leaves the provider link accessible", async ({
  page,
}) => {
  await page.route(/\/[^/]*cerebras[^/]*\.svg$/, (route) => route.abort());
  await page.goto("/providers");
  await page
    .getByRole("searchbox", { name: "Search providers" })
    .fill("Cerebras");
  const link = page.getByRole("link", { name: /Cerebras/ });
  await expect(link.locator("svg.logo[aria-hidden=true]")).toBeVisible();
  await link.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/providers\/cerebras$/);
  await expect(
    page.getByRole("heading", { name: "Cerebras", level: 1 }),
  ).toBeVisible();
});

test("route prices identify each engine's regional rate and billing unit", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 790 });
  await page.goto("/models/amazon-polly/standard");
  const routes = page.getByRole("button", { name: "2 routes" });
  await routes.press("Enter");
  await expect(page).toHaveURL(/panel=routes/);
  for (const [region, amount] of [
    ["us-east-1", "$4.00"],
    ["us-gov-west-1", "$4.80"],
  ]) {
    const group = page.getByRole("group", { name: region, exact: true });
    await expect(group.getByRole("term")).toHaveText("Text input");
    const rate = group.getByRole("definition");
    await expect(rate).toHaveText(amount + " per 1M characters");
    expect(
      await rate.evaluate(
        (el) => el.clientHeight / parseFloat(getComputedStyle(el).lineHeight),
      ),
    ).toBeLessThan(1.1);
    await expect(group.getByText("Official")).toBeVisible();
    await expect(group).not.toContainText("tokens");
    expect(await group.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
      true,
    );
  }
  await routes.press("Enter");
  await expect(routes).toHaveAttribute("aria-expanded", "false");
});
