const { test, expect } = require("./coverage.cjs");

test("guide navigation distinguishes model evaluation, data quality and integration", async ({
  page,
}) => {
  await page.goto("./");
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(
    nav.getByRole("link", { name: "Documentation", exact: true }),
  ).toBeVisible();
  await expect(
    nav.getByRole("link", { name: "Providers", exact: true }),
  ).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "Open catalog" })).toHaveAttribute(
    "href",
    "https://models.wardnai.dev/",
  );
  await expect(
    page.getByRole("button", { name: /server|base URL/i }),
  ).toHaveCount(0);
  const sidebar = page.locator("aside");
  for (const group of ["Using the catalog", "Data quality", "Integrations"]) {
    await expect(sidebar.getByText(group, { exact: true })).toBeVisible();
  }
  await sidebar.getByRole("link", { name: "Sync and freshness" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "How often does the catalog sync?",
  );
  await expect(page.locator("article")).toContainText("30 minutes");
  await nav.getByRole("link", { name: "API Reference" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "API Reference",
  );
  for (const group of ["Models", "Providers", "Deprecations", "Downloads"]) {
    await expect(sidebar.getByText(group, { exact: true })).toBeVisible();
  }
  await sidebar.getByRole("link", { name: "Get provider shard" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Get provider shard",
  );
  await expect(page.locator(".api-path")).toContainText(
    "/v1/shards/{provider}.json",
  );
});

test("the guide sidebar opens the release changelog by keyboard", async ({
  page,
}) => {
  await page.goto("./");
  const link = page
    .locator("aside")
    .getByRole("link", { name: "Changelog", exact: true });
  await expect(link).toBeVisible();
  await link.press("Enter");
  await expect(page).toHaveURL(/\/models\/changelog\/$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Changelog");
  await expect(
    page.getByRole("link", { name: "GitHub releases", exact: true }),
  ).toHaveAttribute(
    "href",
    "https://github.com/abhi1693/ai-model-catalog/releases",
  );
});

test("search opens a generated operation and the keyboard reaches its schema and examples", async ({
  page,
}) => {
  await page.goto("./freshness/");
  const input = page.getByLabel("Search", { exact: true });
  await input.click();
  await input.pressSequentially("Get model");
  await page
    .getByRole("option")
    .filter({ hasText: /Get model/i })
    .first()
    .click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Get model");
  const language = page.getByRole("button", { name: /^Request language:/ });
  await language.press("ArrowDown");
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await expect(language).toHaveText("TypeScript");
  await expect(language).toBeFocused();
  await expect(page.locator(".api-request pre")).toContainText("await fetch");
  const example = page.getByRole("region", { name: "Response example" });
  await example.getByRole("button", { name: "404" }).click();
  await expect(example).toContainText("No matching provider and upstream ID");
  const status = page.getByRole("button", { name: /^Response status:/ });
  await expect(status).toHaveText("404");
  await status.press("ArrowUp");
  await page.keyboard.press("Home");
  await page.keyboard.press("Enter");
  await expect(example).toContainText("inkling-2-small");
  await page
    .getByText("models", { exact: true })
    .locator("xpath=../following-sibling::dd")
    .first()
    .getByText("Show child attributes", { exact: true })
    .first()
    .click();
  await expect(
    page
      .locator(".api-fields code")
      .filter({ hasText: /^upstream_id$/ })
      .last(),
  ).toBeVisible();
  await page.reload();
  await expect(language).toHaveText("TypeScript");
});

for (const guide of ["find-and-compare", "prices"]) {
  test(
    guide +
      " loads the lead screenshot early and enlarges the original on demand",
    async ({ page }) => {
      await page.setViewportSize({ width: 1350, height: 940 });
      await page.goto("./" + guide + "/");
      const shots = page
        .getByRole("article")
        .getByRole("button", { name: /^Enlarge / });
      const first = shots.first().getByRole("img");
      await expect(first).toHaveAttribute("loading", "eager");
      await expect(first).toHaveAttribute("fetchpriority", "high");
      await expect(shots.last().getByRole("img")).toHaveAttribute(
        "loading",
        "lazy",
      );

      const { thumbnail, original } = await first.evaluate(async (img) => {
        await img.decode();
        return { thumbnail: img.currentSrc, original: img.src };
      });
      expect(thumbnail).not.toBe(original);
      const small = await page.request.get(thumbnail);
      const full = await page.request.get(original);
      expect(small.ok()).toBe(true);
      expect(full.ok()).toBe(true);
      expect((await small.body()).length).toBeLessThan(
        (await full.body()).length,
      );
      await shots.first().click();
      const expanded = page
        .getByRole("dialog", { name: "Enlarged screenshot" })
        .getByRole("img");
      await expect(expanded).toHaveJSProperty("src", original);
      await expanded.evaluate((img) => img.decode());
    },
  );
}

test("guide images can be enlarged and dismissed using only the keyboard", async ({
  page,
}) => {
  await page.goto("./prices/");
  const preview = page.getByRole("button", { name: /Enlarge Inkling/ });
  await preview.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Enlarged screenshot" });
  await expect(dialog.getByRole("img")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(preview).toBeFocused();
});

for (const width of [320, 390, 768, 1024, 1440]) {
  test(
    "guides and request examples fit at " + width + "px",
    async ({ page }) => {
      await page.setViewportSize({ width, height: 840 });
      for (const path of [
        "./",
        "./changelog/",
        "./sources/",
        "./prices/",
        "./gateway/",
        "./legal/terms/",
        "./legal/privacy/",
        "./legal/cookies/",
        "./api-reference/models/search-models/",
      ]) {
        await page.goto(path);
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
        const overflow = await page.evaluate(async () => {
          await document.fonts.ready;
          return [
            ...document.querySelectorAll("html, article pre, article table"),
          ]
            .filter((el) => el.scrollWidth > el.clientWidth + 1)
            .map((el) => el.tagName + ": " + el.textContent.slice(0, 50));
        });
        expect.soft(overflow, path).toEqual([]);
      }
      if (width < 997) {
        await page
          .getByRole("button", { name: "Toggle navigation bar" })
          .click();
        await page
          .getByRole("link", { name: "GET Compare models", exact: true })
          .click();
        await expect(page.getByRole("heading", { level: 1 })).toHaveText(
          "Compare models",
        );
      }
    },
  );
}

test("the RSS reference distinguishes an unchanged feed from XML and JSON", async ({
  page,
}) => {
  await page.goto("./api-reference/models/subscribe-to-changes/");
  const example = page.getByRole("region", { name: "Response example" });
  await expect(example.locator("pre")).toContainText("<rss");
  await example.getByRole("button", { name: "304" }).click();
  await expect(example).toContainText("Unchanged feed");
  await expect(example.locator("pre")).toHaveCount(0);
  await example.getByRole("button", { name: "503" }).click();
  await expect(example.locator("pre")).toContainText(
    "Change history unavailable",
  );
});

test("request examples remain selectable when storage is unavailable", async ({
  page,
}) => {
  await page.addInitScript(() => {
    for (const method of ["getItem", "setItem"]) {
      const original = Storage.prototype[method];
      Storage.prototype[method] = function (key, ...args) {
        if (key === "ai-model-catalog.docs.requestLanguage")
          throw new DOMException("Storage blocked", "SecurityError");
        return original.call(this, key, ...args);
      };
    }
  });
  await page.goto("./api-reference/models/get-model/");
  const language = page.getByRole("button", { name: /^Request language:/ });
  await expect(language).toHaveText("cURL");
  await language.click();
  await page.getByRole("menuitemradio", { name: "Python" }).click();
  await expect(language).toHaveText("Python");
  await expect(page.locator(".api-request pre")).toContainText("import");
});

test("readers can find filtered change feeds and the JSON cursor guide from the sidebar", async ({
  page,
}) => {
  await page.goto("./");
  await page
    .locator("aside")
    .getByRole("link", { name: "Changes and RSS", exact: true })
    .press("Enter");
  await expect(page).toHaveURL(/\/models\/changes\/$/);
  const article = page.locator("article");
  await expect(
    article.getByRole("link", { name: "Cerebras price changes", exact: true }),
  ).toHaveAttribute(
    "href",
    "https://models.wardnai.dev/changes?provider=cerebras&kind=price",
  );
  await expect(
    article.getByRole("link", { name: "RSS feed reference" }),
  ).toHaveAttribute(
    "href",
    "/models/api-reference/models/subscribe-to-changes/",
  );
  await expect(article.locator("pre")).toContainText(
    "http://127.0.0.1:8114/v1/changes?provider=cerebras&kind=price",
  );
  await expect(article).toContainText("latest_id");
});

test("API language, response status and Try it survive history without copying inputs to the address", async ({
  page,
}) => {
  await page.goto("./api-reference/models/get-model/");
  const language = page.getByRole("button", { name: /^Request language:/ });
  await expect(language).toBeEnabled();
  await language.press("ArrowDown");
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/language=TypeScript/);
  await expect(language).toBeFocused();
  await page
    .getByRole("region", { name: "Response example" })
    .getByRole("button", { name: "404" })
    .click();
  await page.getByRole("button", { name: "Try it" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/^provider/).fill("private-input");
  expect(page.url()).not.toContain("private-input");
  await expect(page).toHaveURL(/try=true/);
  await page.reload();
  await expect(dialog).toBeVisible();
  await expect(dialog.getByLabel(/^provider/)).toHaveValue("");
  await page.goBack();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("button", { name: "Try it" })).toBeFocused();
  const status = page.getByRole("button", { name: /^Response status:/ });
  await expect(status).toHaveText("404");
  await page.goBack();
  await expect(status).toHaveText("200");
  await expect(language).toHaveText("TypeScript");
  await page.goForward();
  await expect(status).toHaveText("404");
  await expect(page.locator("link[rel=canonical]")).toHaveAttribute(
    "href",
    /\/api-reference\/models\/get-model\/$/,
  );
});

test("the mobile API reference paints with its final layout while noncritical styles are pending", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 820 });
  const styles = Promise.withResolvers();
  await page.route("**/assets/css/*.css", async (route) => {
    await styles.promise;
    await route.continue();
  });
  const measure = () =>
    page.evaluate(() => {
      const heading = document.querySelector("article h1");
      const input = document.querySelector(".api-input");
      return [
        heading?.getBoundingClientRect().y,
        input?.getBoundingClientRect().y,
        document.documentElement.scrollWidth,
      ];
    });
  try {
    await page.goto("./api-reference/models/list-changes/", {
      waitUntil: "commit",
    });
    await page.locator(".api-input").waitFor({ state: "attached" });
    await page.evaluate(() => document.fonts.ready);
    await expect(
      page.getByRole("heading", { name: "List changes", level: 1 }),
    ).toBeVisible({ timeout: 3000 });
    await expect
      .poll(
        () =>
          page.evaluate(
            () => performance.getEntriesByName("first-contentful-paint").length,
          ),
        { timeout: 3000 },
      )
      .toBe(1);
    // Docusaurus adds the code controls after hydration. They must stay
    // inside the example while the rest of the stylesheet is pending.
    await expect(
      page
        .getByRole("region", { name: "Response example" })
        .getByRole("button", { name: /Copy code/ }),
    ).toBeVisible({ timeout: 3000 });
    const before = await measure();
    styles.resolve();
    await page.waitForLoadState();
    const after = await measure();
    for (let i = 0; i < after.length; i++)
      expect(Math.abs(before[i] - after[i])).toBeLessThan(2);
  } finally {
    styles.resolve();
  }
});

test("guide examples and enlarged screenshots use navigable URL options", async ({
  page,
}) => {
  await page.goto("./?ref=demo#first");
  const python = page.getByRole("tab", { name: "Python" });
  await python.click();
  await expect(page).toHaveURL(/ref=demo&language=Python#first$/);
  await expect(page.getByRole("tabpanel")).toContainText("import json");
  await python.press("ArrowRight");
  await expect(page).toHaveURL(/language=TypeScript/);
  await page.reload();
  await expect(page.getByRole("tabpanel")).toContainText("await fetch");
  await page.goBack();
  await expect(python).toHaveAttribute("aria-selected", "true");
  await page.goBack();
  await expect(page.getByRole("tab", { name: "cURL" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.goto("./prices/");
  const open = page.getByRole("button", { name: /Enlarge Inkling/ });
  await open.click();
  await expect(page).toHaveURL(/image=/);
  await page.goBack();
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(open).toBeFocused();
  await page.goForward();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page).not.toHaveURL(/image=/);
});

test("list changes keeps full and summary comparisons separate on reload", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("./api-reference/models/list-changes/");
  const response = page.getByRole("region", { name: "Response", exact: true });
  for (const name of ["items", "after", "comparisons"]) {
    await response
      .getByText(name, { exact: true })
      .first()
      .locator("xpath=../following-sibling::dd/details/summary")
      .press("Enter");
  }
  const detailed = response.getByRole("region", { name: "PriceEvidence" });
  const summary = response.getByRole("region", { name: "ComparisonSummary" });
  await expect(detailed).toBeVisible();
  await expect(
    detailed.getByText("string or null", { exact: true }),
  ).toBeVisible();
  await expect(
    response.getByText("comparisons", { exact: true }).first().locator(".."),
  ).toContainText("object[]");
  await expect(detailed.getByText("input", { exact: true })).toBeVisible();
  await expect(detailed.getByText("compared", { exact: true })).toHaveCount(0);
  await expect(summary.getByText("compared", { exact: true })).toBeVisible();
  await expect(summary.getByText("input", { exact: true })).toHaveCount(0);
  for (const group of [detailed, summary]) {
    await expect(group.getByText("source", { exact: true })).toHaveCount(1);
    await expect(group.getByText("differences", { exact: true })).toHaveCount(
      1,
    );
  }
  await page.reload();
  await expect(summary).toBeVisible();
  await page.goBack();
  await expect(detailed).toBeHidden();
});

test("API expansion and the initial language survive a reload and rapid history changes", async ({
  page,
}) => {
  await page.goto("./api-reference/models/get-model/");
  const lang = page.getByRole("button", { name: /^Request language/ });
  await lang.click();
  await page.getByRole("menuitemradio", { name: "Python" }).click();
  const summary = page
    .getByText("models", { exact: true })
    .locator("xpath=../following-sibling::dd")
    .first()
    .locator("summary", { hasText: "Show child attributes" })
    .first();
  await summary.press("Enter");
  await expect(page).toHaveURL(/field=/);
  await expect(summary).toBeFocused();
  await page.reload();
  await expect(page.locator(".api-fields details[open]")).toHaveCount(1);
  await page.goBack();
  await expect(page.locator(".api-fields details[open]")).toHaveCount(0);
  await page.goBack();
  await expect(lang).toHaveText("cURL");
  await page.goForward();
  await expect(lang).toHaveText("Python");
});

test("operators can go from the sync guide to viewing and changing a schedule", async ({
  page,
}) => {
  await page.goto("./");
  const article = page.locator("article");
  await expect(article).toContainText("provider schedules");
  await article.getByRole("link", { name: "sync guide" }).click();
  await expect(article).toContainText("every hour");
  await article.getByRole("link", { name: "Manage sync schedules" }).click();
  await expect(page).toHaveURL(/self-hosting\/#manage-sync-schedules$/);
  await expect(article).toContainText("python -m catalog scheduler");
  await expect(article).toContainText("python -m catalog worker");
  await expect(article).toContainText(
    "catalog schedule list --provider cerebras",
  );
  await expect(article).toContainText(
    "catalog schedule set --provider cerebras --every 2h",
  );
  await expect(article).toContainText(
    "catalog sync --provider cerebras --model fireworks/accounts/fireworks/models/glm-5p3",
  );
});

test("Quick Start keeps the copy control beside the tabs and exposes more languages", async ({
  page,
}) => {
  await page.goto("./");
  const tab = page.getByRole("tab", { name: "cURL" });
  const copy = page
    .getByRole("tabpanel")
    .getByRole("button", { name: /Copy code/ });
  await expect(copy).toBeVisible();
  const top = await tab.boundingBox();
  const button = await copy.boundingBox();
  expect(
    Math.abs(top.y + top.height / 2 - button.y - button.height / 2),
  ).toBeLessThan(3);
  await expect(tab).toHaveCSS("border-top-width", "0px");
  const more = page.getByRole("button", { name: /More languages/ });
  await more.click();
  await page.getByRole("menuitemradio", { name: "Go", exact: true }).click();
  await expect(page).toHaveURL(/language=Go/);
  await expect(page.getByRole("tabpanel")).toContainText("package main");
  await page.goBack();
  await expect(tab).toHaveAttribute("aria-selected", "true");
  await page.setViewportSize({ width: 320, height: 660 });
  const picker = page.getByRole("button", { name: /Request language:/ });
  await picker.click();
  await page.getByRole("menuitemradio", { name: "C#", exact: true }).click();
  await expect(page).toHaveURL(/language=C%23/);
  await expect(page.getByRole("tabpanel")).toContainText("HttpClient");
  await expect(copy).toBeInViewport();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
});

test("the reference language menu covers scripts and compiled examples with a valid URL", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 650 });
  await page.goto("./api-reference/models/get-model/");
  const button = page.getByRole("button", { name: /Request language:/ });
  for (const [language, syntax] of Object.entries({
    JavaScript: "fetch(",
    Go: "package main",
    "C#": "HttpClient",
    Java: "HttpRequest",
    PHP: "file_get_contents",
    Ruby: "Net::HTTP",
  })) {
    await button.click();
    await page
      .getByRole("menuitemradio", { name: language, exact: true })
      .click();
    await expect(button).toBeFocused();
    await expect(button).toHaveText(language);
    const code = page.locator(".api-request pre");
    await expect(code).toContainText(syntax);
    await expect(code).toContainText(
      "/v1/model?provider=cerebras&upstream_id=inkling-2-small",
    );
    expect(new URL(page.url()).searchParams.get("language")).toBe(language);
  }
  await page.reload();
  await expect(button).toHaveText("Ruby");
  await page.goBack();
  await expect(button).toHaveText("PHP");
});

test("Quick Start keeps keyboard focus on the active language when tabs wrap", async ({
  page,
}) => {
  await page.goto("./?ref=guide#first");
  await page.getByRole("tab", { name: "Python" }).click();
  for (const [key, name] of [
    ["End", "TypeScript"],
    ["ArrowRight", "cURL"],
    ["ArrowLeft", "TypeScript"],
    ["Home", "cURL"],
  ]) {
    await page.keyboard.press(key);
    const active = page.getByRole("tab", { name, exact: true });
    await expect(active).toHaveAttribute("aria-selected", "true");
    await expect(active).toBeFocused();
    await expect(page).toHaveURL("./?ref=guide&language=" + name + "#first");
  }
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("button", { name: /More languages/ }),
  ).toBeFocused();
});

test("the mobile API reference reads in the same order as it appears", async ({
  page,
}) => {
  await page.setViewportSize({ width: 412, height: 823 });
  await page.goto("./api-reference/models/estimate-cost/");
  const example = page.getByRole("region", { name: "Response example" });
  const fields = page.getByRole("heading", { name: "Query parameters" });
  await expect(fields).toBeVisible();
  await expect(example).toBeVisible();
  expect((await example.boundingBox()).y).toBeLessThan(
    (await fields.boundingBox()).y,
  );
  await expect(example.or(fields).first()).toHaveAccessibleName(
    "Response example",
  );
});
