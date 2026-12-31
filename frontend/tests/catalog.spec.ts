import { expect, test } from "./fixtures";
import {
  browseCatalog,
  type BrowsePage,
  type Error as CatalogError,
  getBrowseCatalogUrl,
  getGetCatalogUrl,
} from "../src/api/catalog";

test("catalog loads and can recover when the source is unavailable", async ({
  page,
}) => {
  await page.route("**" + getBrowseCatalogUrl(), (route) =>
    route.fulfill({
      status: 503,
      json: { detail: "Unavailable" } satisfies CatalogError,
    }),
  );
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Models", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("alert").filter({ hasText: "unavailable" }),
  ).toBeVisible();
  await page.unroute("**" + getBrowseCatalogUrl());
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByRole("searchbox")).toBeVisible();
});

test("find Inkling and inspect its price, parameters and source", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("searchbox").fill("inkling-2-small");
  const row = page
    .getByRole("row")
    .filter({ has: page.getByText("Cerebras", { exact: true }) })
    .filter({ hasText: "Inkling 2 Small" });
  await expect(row).toContainText("$0.19");
  await expect(row).toContainText("$1.50");
  await row.getByRole("button", { name: /Inkling 2 Small/ }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Preview");
  await expect(
    dialog.getByRole("heading", { name: "Inkling 2 Small" }),
  ).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(
    dialog.getByRole("button", { name: "Copy model ID" }),
  ).toBeFocused();
  await expect(dialog).toContainText("max_completion_tokens");
  await expect(
    dialog.getByRole("link", { name: /Cerebras/ }).first(),
  ).toHaveAttribute("href", "https://api.cerebras.ai/public/v1/models");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(
    row.getByRole("button", { name: /Inkling 2 Small/ }),
  ).toBeFocused();
});

test("search, filter, clear and browse deprecations", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("combobox", { name: "Provider", exact: true }).click();
  await page.getByRole("option", { name: "Cerebras", exact: true }).click();
  await expect(
    page.getByRole("row").filter({ hasText: "Inkling" }),
  ).toBeVisible();
  await page.getByRole("searchbox").fill("no-match-name");
  await expect(page.getByText("No matching models")).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page.getByRole("searchbox")).toHaveValue("");
  await page.getByRole("link", { name: "Deprecations" }).click();
  await expect(
    page.getByRole("heading", { name: "Deprecations" }),
  ).toBeVisible();
  await expect(page.getByRole("row").nth(1)).toContainText("Deprecated");
  await page.goBack();
  await expect(
    page.getByRole("heading", { name: "Models", exact: true }),
  ).toBeVisible();
});

test("compare prices and page through results", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Input" }).click();
  await expect(
    page.getByRole("columnheader", { name: "Input" }),
  ).toHaveAttribute("aria-sort", "ascending");
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(
    page.getByRole("button", { name: "Previous page" }),
  ).toBeEnabled();
  await page.getByRole("link", { name: "Providers", exact: true }).click();
  await page.getByRole("link", { name: /Cerebras/ }).click();
  await expect(
    page.getByRole("heading", { name: "Cerebras", level: 1 }),
  ).toBeVisible();
  await expect(page).toHaveURL(/\/providers\/cerebras$/);
});

test("keeps the fresh catalog when moving between sections", async ({
  page,
}) => {
  let reads = 0;
  page.on("request", (request) => {
    if (request.url().endsWith(getBrowseCatalogUrl())) reads++;
  });
  const firstRequest = page.waitForResponse((response) =>
    response.url().endsWith(getBrowseCatalogUrl()),
  );
  await page.goto("/");
  await expect(page.getByRole("searchbox")).toBeVisible();
  expect((await firstRequest).ok()).toBe(true);
  await expect(
    page.getByRole("status", { name: "Loading models" }),
  ).toBeHidden();
  const initialReads = reads;
  expect(initialReads).toBeGreaterThan(0);
  await page.getByRole("link", { name: "Providers", exact: true }).click();
  await expect(page.getByRole("link", { name: /Cerebras/ })).toBeVisible();
  expect(reads).toBe(initialReads);
});

test("detail prices occupy one row, including cache reads", async ({
  page,
}) => {
  const data: BrowsePage = {
    schema_version: 1,
    sources: [],
    total: 1,
    related: [],
    providers: [],
    statuses: [],
    capabilities: [],
    models: [
      {
        name: "Example",
        upstream_id: "example",
        provider: "openai",
        provider_name: "OpenAI",
        status: "active",
        source: "https://models.dev/api.json",
        prices: { input: "2.5", output: "10", cache_read: "1.25" },
      },
    ],
  };
  await page.route("**" + getBrowseCatalogUrl(), (route) =>
    route.fulfill({ json: data }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Example", exact: true }).click();
  const pricing = page
    .getByRole("dialog")
    .getByRole("table", { name: "Pricing" });
  await expect(pricing.getByRole("columnheader")).toHaveText([
    "Input",
    "Output",
    "Cache read",
  ]);
  await expect(pricing.locator("tbody tr")).toHaveCount(1);
  await expect(pricing.getByRole("cell")).toHaveText([
    "$2.50",
    "$10.00",
    "$1.25",
  ]);
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 760 });
    await expect(pricing).toBeVisible();
    expect(
      await pricing.evaluate(
        (el) =>
          el.getBoundingClientRect().width <=
          el.parentElement!.getBoundingClientRect().width,
      ),
    ).toBe(true);
  }
});

test("model identity fits in a compact header without repeating the ID", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("searchbox").fill("gpt-6.3-astra-healthcare");
  await page
    .getByRole("row")
    .filter({ has: page.getByText("OpenAI", { exact: true }) })
    .getByRole("button", { name: "GPT-6.3 Astra Healthcare", exact: true })
    .click();
  const dialog = page.getByRole("dialog");
  const identity = dialog.getByRole("group", { name: "Model identity" });
  await expect(identity).toContainText("OpenAI");
  await expect(identity).toContainText("Active");
  await expect(identity).toContainText("openai/gpt-6.3-astra-healthcare");
  expect(
    await identity.evaluate((el) => el.getBoundingClientRect().height),
  ).toBeLessThanOrEqual(74);
  expect(
    (await dialog.innerText()).match(/gpt-6\.3-astra-healthcare/g),
  ).toHaveLength(1);
});

test("details use desktop space and stay within a phone screen", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page
    .getByRole("button", { name: "Inkling 2 Small", exact: true })
    .click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  expect(await dialog.evaluate((el) => el.clientWidth)).toBeGreaterThanOrEqual(
    760,
  );
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await dialog.evaluate((el) => el.scrollWidth)).toBeLessThanOrEqual(
    320,
  );
});

test("only supported capabilities and parameters appear, without empty headings", async ({
  page,
}) => {
  const data: BrowsePage = {
    schema_version: 1,
    sources: [],
    total: 2,
    related: [],
    providers: [],
    statuses: [],
    capabilities: [],
    models: [
      {
        name: "Partial",
        upstream_id: "partial",
        provider: "openai",
        provider_name: "OpenAI",
        status: "active",
        source: "https://models.dev/api.json",
        parameters: { temperature: false, seed: true, topP: true, top_k: true },
        capabilities: { tools: true, vision: false },
      },
      {
        name: "Unknown",
        upstream_id: "unknown",
        provider: "openai",
        provider_name: "OpenAI",
        status: "active",
        source: "https://models.dev/api.json",
        parameters: { temperature: false },
      },
    ],
  };
  await page.route("**" + getBrowseCatalogUrl(), (route) =>
    route.fulfill({ json: data }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Partial", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("seed");
  await expect(dialog.getByRole("listitem")).toHaveText([
    "Tools",
    "seed",
    "top_k",
    "topP",
  ]);
  await expect(dialog).toContainText("Tools");
  await expect(dialog).not.toContainText(/temperature|Vision/);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Unknown", exact: true }).click();
  await expect(dialog).toBeVisible();
  await expect(
    dialog.getByRole("heading", { name: /Parameters|Capabilities/ }),
  ).toHaveCount(0);
});

test("a distinct canonical model stays in details without adding a third header line", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("searchbox").fill("gpt-daybreak-red-latest");
  await page.getByRole("button", { name: "Daybreak Red", exact: true }).click();
  const dialog = page.getByRole("dialog");
  const identity = dialog.getByRole("group", { name: "Model identity" });
  await expect(identity).toContainText("gpt-daybreak-red-latest");
  await expect(identity).toContainText("Deprecated");
  expect(await identity.evaluate((el) => el.clientHeight)).toBeLessThanOrEqual(
    70,
  );
  await expect(identity).not.toContainText("openai/gpt-5.6-cyber");
  await expect(dialog).toContainText("openai/gpt-5.6-cyber");
});

test("tiered rates, reasoning options and provenance remain legible on mobile", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("searchbox").fill("gpt-6.2-sol");
  await page
    .getByRole("row")
    .filter({ has: page.getByText("OpenAI", { exact: true }) })
    .getByRole("button", { name: "GPT-6.2 Sol", exact: true })
    .click();
  const dialog = page.getByRole("dialog");
  const table = dialog.getByRole("table", { name: "Pricing" });
  await expect(table.getByRole("rowheader")).toHaveText(["Base", "> 272,000"]);
  await expect(
    dialog
      .getByRole("list", { name: "Reasoning effort" })
      .getByRole("listitem"),
  ).toHaveText(["Low", "Medium", "High", "Xhigh", "Max"]);
  await expect(dialog.getByRole("group", { name: "Sources" })).toContainText(
    "Models.dev",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await table.evaluate(
      (el) => el.scrollWidth <= el.parentElement!.clientWidth,
    ),
  ).toBe(true);
});

test("an image listing without rates or limits shows only known modalities", async ({
  page,
}) => {
  const data: BrowsePage = {
    schema_version: 1,
    sources: [],
    total: 1,
    related: [],
    providers: [],
    statuses: [],
    capabilities: [],
    models: [
      {
        name: "Image",
        upstream_id: "image",
        provider: "openai",
        provider_name: "OpenAI",
        status: "deprecated",
        source: "https://models.dev/api.json",
        inputs: ["text", "image"],
        outputs: ["image"],
      },
    ],
  };
  await page.route("**" + getBrowseCatalogUrl(), (route) =>
    route.fulfill({ json: data }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Image", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("text, image");
  await expect(dialog).not.toContainText(
    /Context window|Max output|USD per|Pricing unavailable|—/,
  );
  await expect(
    dialog.getByRole("heading", { name: "Modalities", exact: true }),
  ).toBeVisible();
});

test("official alternatives and retirement dates are discoverable without losing filters", async ({
  page,
}) => {
  await page.goto("/deprecations");
  await page.getByRole("searchbox").fill("gpt-image-2");
  await page.getByRole("button", { name: "gpt-image-2", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Feb 10, 2027");
  await expect(dialog).toContainText("gpt-image-2.6-sunburst");
  await expect(dialog).toContainText("gpt-image-2.6-flare");
  await expect(
    dialog.getByRole("link", { name: "Deprecation notice" }),
  ).toHaveAttribute(
    "href",
    "https://developers.openai.com/api/docs/deprecations",
  );
  await page.keyboard.press("Escape");
  await page.getByRole("searchbox").fill("gpt-4o");
  await page
    .getByRole("row")
    .filter({ has: page.getByText("OpenAI", { exact: true }) })
    .getByRole("button", { name: "GPT-4o", exact: true })
    .click();
  await dialog.getByRole("button", { name: "gpt-6-luna" }).click();
  await expect(
    dialog.getByRole("heading", { name: "GPT-6 Luna", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("searchbox")).toHaveValue("gpt-4o");
});

test("copy the displayed model ID from the dialog by mouse or keyboard", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("searchbox").fill("gpt-daybreak-red-latest");
  await page.getByRole("button", { name: "Daybreak Red", exact: true }).click();
  const id = page.getByRole("button", { name: "Copy model ID" });
  await expect(id).toBeVisible();
  expect(
    await id.locator("svg").evaluate((icon) => getComputedStyle(icon).opacity),
  ).toBe("1");
  await id.hover();
  await expect(id).toHaveCSS("cursor", "pointer");
  await expect(page.getByRole("tooltip")).toHaveText("Click to copy model ID");
  await page.evaluate(() => {
    Object.defineProperty(navigator, "clipboard", {
      value: undefined,
      configurable: true,
    });
    document.addEventListener("copy", (event) => {
      event.preventDefault();
      document.documentElement.dataset.copied = window
        .getSelection()
        ?.toString();
    });
  });
  await id.click();
  await expect(page.getByRole("tooltip")).toHaveText("Copied");
  await expect(page.locator("html")).toHaveAttribute(
    "data-copied",
    "gpt-daybreak-red-latest",
  );
  await page.evaluate(() => {
    Object.defineProperty(navigator, "clipboard", {
      value: {
        writeText: async (text: string) => {
          document.documentElement.dataset.clipboard = text;
        },
      },
      configurable: true,
    });
  });
  await id.press("Enter");
  await expect(page.locator("html")).toHaveAttribute(
    "data-clipboard",
    "gpt-daybreak-red-latest",
  );
  await expect(id).toBeFocused();
});

test("canonical ID copies separately and fits beside the source on desktop", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("searchbox").fill("accounts/fireworks/models/glm-5p3");
  const row = page.getByRole("row").filter({
    has: page.getByText("accounts/fireworks/models/glm-5p3", { exact: true }),
  });
  await row.getByRole("button", { name: "GLM 5.3", exact: true }).click();
  const sources = page.getByRole("group", { name: "Sources" });
  await expect(sources).toBeVisible();
  expect(await sources.evaluate((el) => el.clientHeight)).toBeLessThan(60);
  const id = sources.getByRole("button", { name: "Copy canonical ID" });
  await expect(id).toContainText("zhipuai/glm-5.3");
  await page.evaluate(() =>
    Object.defineProperty(navigator, "clipboard", {
      value: {
        writeText: async (text: string) => {
          document.documentElement.dataset.clipboard = text;
        },
      },
    }),
  );
  await id.click();
  await expect(page.locator("html")).toHaveAttribute(
    "data-clipboard",
    "zhipuai/glm-5.3",
  );
  await expect(sources.getByRole("tooltip")).toHaveText("Copied");
});

test("GLM details fit a short desktop viewport without scrolling", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1120, height: 600 });
  await page.goto("/");
  await page.getByRole("searchbox").fill("accounts/fireworks/models/glm-5p3");
  await page.getByRole("button", { name: "GLM 5.3", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  expect(await dialog.evaluate((el) => el.scrollHeight - el.clientHeight)).toBe(
    0,
  );
});

for (const width of [320, 390, 740, 768, 841, 1001, 1161, 1440]) {
  test(
    "browse, sort and inspect the catalog at " + width + "px",
    async ({ page }) => {
      await page.setViewportSize({ width, height: width === 740 ? 375 : 844 });
      await page.goto("/");
      await expect(page.getByRole("searchbox")).toBeVisible();
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
      expect(
        await page
          .locator(".panel")
          .evaluate((el) => el.scrollWidth - el.clientWidth),
      ).toBeLessThanOrEqual(1);
      if (width <= 740) {
        await page.getByRole("combobox", { name: "Sort by" }).click();
        await page.getByRole("option", { name: "Input", exact: true }).click();
        await page.getByRole("button", { name: "Sort descending" }).click();
      } else {
        await page.getByRole("button", { name: "Input", exact: true }).click();
      }
      await page
        .getByRole("searchbox")
        .fill("accounts/fireworks/models/glm-5p3");
      await page.getByRole("button", { name: "GLM 5.3", exact: true }).click();
      const dialog = page.getByRole("dialog");
      await expect(dialog).toBeVisible();
      expect(
        await dialog.evaluate((el) => el.scrollWidth - el.clientWidth),
      ).toBeLessThanOrEqual(1);
      await dialog.getByRole("button", { name: "Close", exact: true }).click();
      await page.getByRole("link", { name: "Providers", exact: true }).click();
      await expect(page.getByRole("link", { name: /Cerebras/ })).toBeVisible();
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
    },
  );
}

test("the footer tooltip opens above the ID without adding scroll", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto("/");
  await page.getByRole("searchbox").fill("gpt-daybreak-red-latest");
  await page.getByRole("button", { name: "Daybreak Red", exact: true }).click();
  const dialog = page.getByRole("dialog");
  const id = dialog.getByRole("button", { name: "Copy canonical ID" });
  await expect(id).toBeInViewport({ ratio: 1 });
  await id.hover();
  const tip = dialog.getByRole("tooltip");
  await expect(tip).toBeVisible();
  expect(
    (await tip.boundingBox())!.y + (await tip.boundingBox())!.height,
  ).toBeLessThan((await id.boundingBox())!.y);
  expect(await dialog.evaluate((el) => el.scrollHeight - el.clientHeight)).toBe(
    0,
  );

  await page.mouse.move(0, 0);
  await page.setViewportSize({ width: 320, height: 480 });
  await id.scrollIntoViewIfNeeded();
  const height = await dialog.evaluate((el) => el.scrollHeight);
  await id.hover();
  await expect(tip).toBeInViewport({ ratio: 1 });
  expect(await dialog.evaluate((el) => el.scrollHeight)).toBe(height);
});

test("custom provider picker is keyboard accessible and stays within the screen", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 560 });
  await page.goto("/");
  const provider = page.getByRole("combobox", {
    name: "Provider",
    exact: true,
  });
  await provider.click();
  const listbox = page.getByRole("listbox");
  await expect(listbox).toBeVisible();
  const box = await listbox.boundingBox();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(320);
  expect(box!.y + box!.height).toBeLessThanOrEqual(560);
  await page.keyboard.press("Escape");
  await expect(provider).toBeFocused();
  await provider.press("Enter");
  await page.keyboard.type("cere");
  await page.keyboard.press("Enter");
  await expect(provider).toContainText("Cerebras");
  await expect(
    page.getByRole("button", { name: "Inkling 2 Small" }),
  ).toBeVisible();
});

test("capability icons keep labels and selection distinct on narrow screens", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 760 });
  await page.goto("/");
  const picker = page.getByRole("combobox", { name: "Capabilities" });
  await expect(picker).toBeEnabled();
  await picker.press("Enter");
  const vision = page.getByRole("option", { name: "Vision", exact: true });
  const tools = page.getByRole("option", { name: "Tools", exact: true });
  const { capabilities } = await browseCatalog();
  const menu = page.getByRole("listbox");
  const icons = 'svg[aria-hidden="true"]';
  const options = menu.getByRole("option");
  await expect(options).toHaveCount(capabilities.length);
  await expect(
    options.filter({ has: page.locator(icons + ":visible") }),
  ).toHaveCount(capabilities.length);
  // The fixture includes Citations. Live providers may not advertise it.
  await expect(
    menu.getByRole("option", { name: "Citations", exact: true }),
  ).toHaveCount(capabilities.includes("citations") ? 1 : 0);
  await expect(vision.locator(icons)).toBeVisible();
  await expect(tools.locator(icons)).toBeVisible();
  expect(await vision.locator(icons).innerHTML()).not.toBe(
    await tools.locator(icons).innerHTML(),
  );
  const structured = page.getByRole("option", { name: "Structured outputs" });
  const width = await menu.evaluate((node) => node.clientWidth);
  await structured.click();
  await expect(structured).toHaveAttribute("aria-selected", "true");
  await expect(structured.locator(icons)).toHaveCount(2);
  expect(await menu.evaluate((node) => node.clientWidth)).toBe(width);
  await page.keyboard.press("Escape");
  await expect(picker).toBeFocused();
  await expect(picker).toHaveText("Capabilities (1)");
  expect(
    await picker
      .getByText("Capabilities (1)")
      .evaluate((node) => node.scrollWidth <= node.clientWidth),
  ).toBe(true);
});

test("multiple capabilities require every selection and can be removed separately", async ({
  page,
}) => {
  await page.goto("/providers/cohere");
  await expect(
    page.getByRole("button", { name: "Command A Plus", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Command A Vision", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Command A Reasoning", exact: true }),
  ).toBeVisible();
  const picker = page.getByRole("combobox", { name: "Capabilities" });
  const initialWidth = await picker.evaluate((node) => node.clientWidth);
  await picker.click();
  await page.getByRole("option", { name: "Vision", exact: true }).click();
  await expect(page.getByRole("listbox")).toBeVisible();
  await page.getByRole("option", { name: "Tools", exact: true }).click();
  await expect(page.getByRole("option", { selected: true })).toHaveCount(2);
  expect(await picker.evaluate((node) => node.clientWidth)).toBe(initialWidth);
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("button", { name: "Command A Plus" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: /Command A Vision|Command A Reasoning/ }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Remove Tools" }).click();
  await expect(
    page.getByRole("button", { name: "Command A Vision" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Command A Reasoning" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Remove Vision" }).click();
  await expect(
    page.getByRole("button", { name: "Command A Reasoning" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Clear filters" })).toHaveCount(
    0,
  );
  await expect(
    page.getByRole("heading", { name: "Cohere", level: 1 }),
  ).toBeVisible();
});

test("search providers inside the menu and recover from no matches", async ({
  page,
}) => {
  await page.goto("/");
  const provider = page.getByRole("combobox", {
    name: "Provider",
    exact: true,
  });
  await provider.click();
  const search = page.getByPlaceholder("Search providers…");
  await expect(search).toBeFocused();
  await search.fill("absent-123");
  await expect(page.getByText("No providers found")).toBeVisible();
  await search.fill("cere");
  await expect(page.getByRole("option")).toHaveCount(1);
  await search.press("ArrowDown");
  await search.press("Enter");
  await expect(provider).toContainText("Cerebras");
  await provider.click();
  await expect(search).toHaveValue("");
  await page.keyboard.press("Escape");
  await expect(provider).toBeFocused();
});

test("the table loads only the requested page with filtering and sorting on the server", async ({
  page,
}) => {
  const urls: string[] = [];
  page.on("request", (req) => urls.push(new URL(req.url()).pathname));
  const response = page.waitForResponse("**" + getBrowseCatalogUrl(), {
    timeout: 5000,
  });
  await page.goto("/");
  const data: unknown = await (await response).json();
  if (
    !data ||
    typeof data !== "object" ||
    !("models" in data) ||
    !("total" in data) ||
    !Array.isArray(data.models)
  )
    throw new Error("Missing first page");
  const first: unknown = data.models[0];
  expect(data.total).toBeGreaterThan(20);
  expect(data.models).toHaveLength(20);
  const next = page.waitForResponse("**" + getBrowseCatalogUrl({ offset: 20 }));
  await page.getByRole("button", { name: "Next page" }).click();
  const second: unknown = await (await next).json();
  expect(second).toHaveProperty("models.0");
  expect(second).not.toHaveProperty("models.0", first);
  await expect(
    page.getByRole("button", { name: "Previous page" }),
  ).toBeEnabled();
  await page.getByRole("searchbox").fill("accounts/fireworks/models/glm-5p3");
  await expect(
    page.getByRole("button", { name: "GLM 5.3", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: /^(Previous|Next) page$/ }),
  ).toHaveCount(0);
  expect(urls).not.toContain(getGetCatalogUrl());
});

test("a browser search logs the API request ID without the search term", async ({
  page,
}) => {
  const term = "test-query-console-redaction";
  const messages: string[] = [];
  page.on("console", (message) => {
    if (message.text().includes("api.request")) messages.push(message.text());
  });
  await page.goto("/");
  const browse = getBrowseCatalogUrl();
  const pending = page.waitForResponse((candidate) => {
    const request = new URL(candidate.url());
    return (
      request.pathname === browse && request.searchParams.get("q") === term
    );
  });
  await page.getByRole("searchbox").fill(term);
  const response = await pending;
  expect(response.status()).toBe(200);
  const id = response.headers()["x-request-id"];
  expect(id).toMatch(/^[0-9a-f]{32}$/);
  await expect(page.getByText("No matching models")).toBeVisible();
  const level = await page.locator("html").getAttribute("data-log-level");
  if (level === "INFO" || level === "DEBUG") {
    await expect
      .poll(() =>
        messages.some(
          (message) => message.includes(id) && message.includes("browser"),
        ),
      )
      .toBe(true);
  } else {
    expect(messages.join(" ")).not.toContain(id);
  }
  expect(messages.join(" ")).not.toContain(term);
});
