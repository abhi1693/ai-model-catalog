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
