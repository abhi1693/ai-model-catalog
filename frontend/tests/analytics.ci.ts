import { expect, test } from "./fixtures";

test.describe("without JavaScript", () => {
  test.use({ javaScriptEnabled: false });
  test("the configured site keeps the policy readable without an inactive prompt", async ({
    page,
  }) => {
    await page.goto("http://127.0.0.1:3001/legal/cookies");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(
      "Cookie Policy",
    );
    await expect(
      page.getByText("Allow analytics cookies?", { exact: true }),
    ).toBeHidden();
    await expect(
      page.locator('script[src*="googletagmanager.com"]'),
    ).toHaveCount(0);
  });
});

test("a first visit shows the notice while scripts load and a saved choice prevents a flash", async ({
  page,
}) => {
  let scripts = Promise.withResolvers<void>();
  await page.route("**/_next/static/chunks/*.js*", async (route) => {
    await scripts.promise;
    await route.continue();
  });
  const heading = page.getByText("Allow analytics cookies?", { exact: true });
  try {
    await page.goto("http://127.0.0.1:3001/legal/terms", {
      waitUntil: "commit",
    });
    await expect(heading).toBeVisible();
    expect(await page.evaluate(() => "dataLayer" in window)).toBe(false);
  } finally {
    scripts.resolve();
  }
  await page.getByRole("button", { name: "Decline analytics" }).click();
  scripts = Promise.withResolvers<void>();
  try {
    await page.reload({ waitUntil: "commit" });
    await expect(page.getByRole("contentinfo")).toBeVisible();
    await expect(heading).toBeHidden();
  } finally {
    scripts.resolve();
  }
  await expect(
    page.getByRole("button", { name: "Cookie settings" }),
  ).toBeEnabled();
  await expect(heading).toHaveCount(0);
});

test("analytics waits for permission and initializes once across app navigation", async ({
  page,
}) => {
  const requests: string[] = [];
  await page.route("https://www.googletagmanager.com/**", (route) => {
    requests.push(route.request().url());
    return route.fulfill({ contentType: "application/javascript", body: "" });
  });
  await page.goto("/");
  await expect(page.locator('script[src*="googletagmanager.com"]')).toHaveCount(
    0,
  );
  expect(await page.evaluate(() => "dataLayer" in window)).toBe(false);
  await expect(
    page.getByRole("button", { name: "Cookie settings" }),
  ).toHaveCount(0);

  await page.goto("http://127.0.0.1:3001/");
  const prompt = page.getByRole("region", { name: "Analytics cookies" });
  await expect(prompt).toBeVisible();
  expect(requests).toEqual([]);
  expect(await page.evaluate(() => "dataLayer" in window)).toBe(false);
  await expect(
    prompt.getByRole("link", { name: "Cookie Policy" }),
  ).toHaveAttribute("href", "/legal/cookies");
  await prompt.getByRole("button", { name: "Allow analytics" }).press("Enter");
  await expect(prompt).toHaveCount(0);
  await expect(
    page.locator('script[src*="googletagmanager.com"]'),
  ).toHaveJSProperty("async", true);
  await page
    .getByRole("link", { name: "Providers", exact: true })
    .first()
    .click();
  await expect(page).toHaveURL("http://127.0.0.1:3001/providers");
  expect(requests).toEqual([
    "https://www.googletagmanager.com/gtm.js?id=GTM-TEST123",
  ]);
  expect(
    await page.evaluate(() => {
      const layer: unknown = Reflect.get(window, "dataLayer");
      if (!Array.isArray(layer))
        throw new Error("Missing analytics data layer");
      return layer.map((entry: ArrayLike<unknown>) => [
        entry[0],
        entry[1] instanceof Date,
      ]);
    }),
  ).toEqual([["js", true]]);
});

test("declining, changing and withdrawing analytics consent work from the footer", async ({
  page,
}) => {
  const requests: string[] = [];
  await page.route("https://www.googletagmanager.com/**", (route) => {
    requests.push(route.request().url());
    return route.fulfill({ contentType: "application/javascript", body: "" });
  });
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("http://127.0.0.1:3001/");
  const prompt = page.getByRole("region", { name: "Analytics cookies" });
  const settings = page
    .getByRole("contentinfo")
    .getByRole("button", { name: "Cookie settings" });
  const decline = prompt.getByRole("button", { name: "Decline analytics" });
  await expect(decline).toBeInViewport();
  await page.keyboard.press("End");
  await expect(settings).toBeInViewport();
  await settings.click({ trial: true, timeout: 2500 });
  await expect(prompt).toBeVisible();
  expect(
    await page.evaluate(
      () =>
        document.documentElement.scrollWidth <=
        document.documentElement.clientWidth,
    ),
  ).toBe(true);
  await decline.click();
  await page.reload();
  await expect(settings).toBeEnabled();
  await expect(prompt).toHaveCount(0);
  await settings.press("Enter");
  await expect(prompt).toContainText("Analytics cookies are off");
  await expect(prompt).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(settings).toBeFocused();
  await expect(prompt).toHaveCount(0);
  expect(requests).toEqual([]);

  await settings.click();
  await prompt.getByRole("button", { name: "Allow analytics" }).click();
  await expect.poll(() => requests.length).toBe(1);
  await page.reload();
  await expect.poll(() => requests.length).toBe(2);
  await expect(prompt).toHaveCount(0);
  await settings.press("Enter");
  await expect(prompt).toContainText("Analytics cookies are on");
  await Promise.all([page.waitForEvent("load"), decline.press("Enter")]);
  await expect(settings).toBeEnabled();
  await expect(prompt).toHaveCount(0);
  expect(await page.evaluate(() => "dataLayer" in window)).toBe(false);
  expect(requests).toHaveLength(2);
});

test("blocked storage leaves analytics off and the catalog usable", async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, "localStorage", {
      get() {
        throw new DOMException("Storage blocked", "SecurityError");
      },
    });
  });
  await page.route("https://www.googletagmanager.com/**", (route) =>
    route.abort(),
  );
  await page.goto("http://127.0.0.1:3001/");
  await page.getByRole("button", { name: "Decline analytics" }).click();
  await expect(
    page.getByRole("region", { name: "Analytics cookies" }),
  ).toHaveCount(0);
  await expect(page.getByRole("searchbox")).toBeEnabled();
  expect(await page.evaluate(() => "dataLayer" in window)).toBe(false);
});

test("the consent notice leaves keyboard focus on catalog results visible", async ({
  page,
}) => {
  await page.setViewportSize({ width: 412, height: 823 });
  await page.goto("http://127.0.0.1:3001/");
  const prompt = page.getByRole("region", { name: "Analytics cookies" });
  await expect(prompt).toBeInViewport();
  const model = page
    .getByRole("button", { name: "gpt-6.2-astra", exact: true })
    .first();
  await model.focus();
  await expect(model).toBeFocused();
  await expect(model).toBeInViewport();
  expect(
    await model.evaluate((button) => {
      const box = button.getBoundingClientRect();
      return button.contains(
        document.elementFromPoint(
          box.x + box.width / 2,
          box.y + box.height / 2,
        ),
      );
    }),
  ).toBe(true);
  await expect(prompt).toBeAttached();
  const notice = await prompt.boundingBox();
  const dismiss = await prompt
    .getByRole("button", { name: "Dismiss analytics prompt" })
    .boundingBox();
  if (!notice || !dismiss) throw new Error("Missing analytics controls");
  expect(dismiss.y).toBeGreaterThanOrEqual(notice.y);
  expect(dismiss.y + dismiss.height).toBeLessThanOrEqual(
    notice.y + notice.height,
  );
});

test("leaving search to select a model keeps the click on the comparison button", async ({
  page,
}) => {
  await page.setViewportSize({ width: 640, height: 450 });
  await page.goto("http://127.0.0.1:3001/");
  const prompt = page.getByRole("region", { name: "Analytics cookies" });
  await expect(prompt).toBeInViewport();
  await page.getByRole("searchbox").focus();
  await page.getByRole("button", { name: "Add to comparison" }).first().click();
  const selection = page.getByRole("group", { name: "Selected models" });
  await expect(selection).toBeInViewport();
  await expect(prompt).toBeInViewport();
  const bar = await selection.boundingBox();
  const notice = await prompt.boundingBox();
  if (!bar || !notice)
    throw new Error("Missing comparison or consent controls");
  expect(notice.y + notice.height).toBeLessThanOrEqual(bar.y);
  expect(await page.evaluate(() => "dataLayer" in window)).toBe(false);
});

test("a full storage quota cannot restore a withdrawn grant on reload", async ({
  page,
}) => {
  const requests: string[] = [];
  await page.route("https://www.googletagmanager.com/**", (route) => {
    requests.push(route.request().url());
    return route.fulfill({ contentType: "application/javascript", body: "" });
  });
  await page.goto("http://127.0.0.1:3001/legal/cookies");
  const prompt = page.getByRole("region", { name: "Analytics cookies" });
  const settings = page.getByRole("button", { name: "Cookie settings" });
  await prompt
    .getByRole("button", { name: "Dismiss analytics prompt" })
    .click();
  await expect(prompt).toHaveCount(0);
  expect(requests).toEqual([]);
  await settings.click();
  await prompt.getByRole("button", { name: "Allow analytics" }).click();
  await expect.poll(() => requests.length).toBe(1);
  await page.evaluate(() => {
    Storage.prototype.setItem = () => {
      throw new DOMException("Quota exceeded", "QuotaExceededError");
    };
  });
  await settings.click();
  await Promise.all([
    page.waitForEvent("load"),
    prompt.getByRole("button", { name: "Decline analytics" }).click(),
  ]);
  await expect(settings).toBeEnabled();
  expect(await page.evaluate(() => "dataLayer" in window)).toBe(false);
  expect(requests).toHaveLength(1);
});

test("an unknown choice never grants permission and withdrawal reaches other open tabs", async ({
  page,
  context,
}) => {
  const url = "http://127.0.0.1:3001/";
  const requests: string[] = [];
  await context.route("https://www.googletagmanager.com/**", (route) => {
    requests.push(route.request().url());
    return route.fulfill({ contentType: "application/javascript", body: "" });
  });
  await page.goto(url);
  await page.getByRole("button", { name: "Decline analytics" }).click();
  await page.evaluate(() => {
    const entry = Object.keys(localStorage).find((key) =>
      key.includes("GTM-TEST123"),
    );
    if (!entry) throw new Error("Missing saved choice");
    localStorage.setItem(entry, "invalid");
  });
  await page.reload();
  const allow = page.getByRole("button", { name: "Allow analytics" });
  await expect(allow).toBeVisible();
  expect(requests).toEqual([]);
  await allow.click();
  const other = await context.newPage();
  await other.goto(url + "providers");
  await expect.poll(() => requests.length).toBe(2);
  await page.getByRole("button", { name: "Cookie settings" }).click();
  await Promise.all([
    page.waitForEvent("load"),
    other.waitForEvent("load"),
    page.getByRole("button", { name: "Decline analytics" }).click(),
  ]);
  await expect(
    other.getByRole("button", { name: "Cookie settings" }),
  ).toBeEnabled();
  expect(await other.evaluate(() => "dataLayer" in window)).toBe(false);
  expect(requests).toHaveLength(2);
});

test("settings reflect each choice and repeated approval loads analytics only once", async ({
  page,
}) => {
  const requests: string[] = [];
  await page.route("https://www.googletagmanager.com/**", (route) => {
    requests.push(route.request().url());
    return route.fulfill({ contentType: "application/javascript", body: "" });
  });
  await page.goto("http://127.0.0.1:3001/legal/cookies");
  const prompt = page.getByRole("region", { name: "Analytics cookies" });
  const settings = page.getByRole("button", { name: "Cookie settings" });
  await expect(prompt).toContainText(
    "These cookies help us measure site traffic.",
  );
  await settings.focus();
  await expect(settings).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(settings).toBeFocused();
  await expect(prompt).toBeAttached();
  await settings.press("Enter");
  await expect(prompt).toBeFocused();
  await prompt.getByRole("button", { name: "Decline analytics" }).click();
  await expect(settings).toBeFocused();
  await settings.press("Enter");
  await expect(prompt).toContainText("Analytics cookies are off");
  await page.keyboard.press("Escape");
  await expect(settings).toBeFocused();
  expect(requests).toHaveLength(0);
  const allow = prompt.getByRole("button", { name: "Allow analytics" });
  await settings.click();
  await allow.click();
  await expect.poll(() => requests.length).toBe(1);
  await settings.click();
  await expect(prompt).toContainText("Analytics cookies are on");
  await expect(prompt).toContainText(
    "Turning analytics off reloads this page.",
  );
  await allow.click();
  await expect(prompt).toHaveCount(0);
  await expect(page.locator('script[src*="googletagmanager.com"]')).toHaveCount(
    1,
  );
  expect(requests).toHaveLength(1);
});

test("clearing site data and restoring a cached page refresh the consent choice", async ({
  page,
  context,
}) => {
  const url = "http://127.0.0.1:3001/legal/privacy";
  await page.goto(url);
  const prompt = page.getByRole("region", { name: "Analytics cookies" });
  await prompt.getByRole("button", { name: "Decline analytics" }).click();
  const other = await context.newPage();
  await other.goto(url);
  await other.evaluate(() => localStorage.clear());
  await expect(prompt).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(prompt).toHaveCount(0);
  await page.evaluate(() =>
    window.dispatchEvent(
      new PageTransitionEvent("pageshow", { persisted: false }),
    ),
  );
  await expect(prompt).toHaveCount(0);
  await page.evaluate(() =>
    window.dispatchEvent(
      new PageTransitionEvent("pageshow", { persisted: true }),
    ),
  );
  await expect(prompt).toBeVisible();
  expect(await page.evaluate(() => "dataLayer" in window)).toBe(false);
});

test("the consent card stays near the lower left and keeps both actions reachable", async ({
  page,
}) => {
  await page.goto("http://127.0.0.1:3001/changes");
  const card = page.getByRole("region", { name: "Analytics cookies" });
  for (const width of [1366, 390, 320]) {
    await page.setViewportSize({ width, height: 720 });
    await expect(card).toBeInViewport();
    const bounds = await card.boundingBox();
    expect(bounds?.x).toBeLessThanOrEqual(width > 700 ? 25 : 13);
    expect(bounds?.width).toBeLessThanOrEqual(410);
    expect(720 - bounds!.y - bounds!.height).toBeLessThanOrEqual(25);
    for (const name of ["Decline analytics", "Allow analytics"]) {
      const action = card.getByRole("button", { name });
      await expect(action).toBeInViewport({ ratio: 1 });
      expect((await action.boundingBox())?.height).toBeGreaterThanOrEqual(42);
    }
  }
});
