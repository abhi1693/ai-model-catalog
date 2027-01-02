const { test, expect } = require("./coverage.cjs");

async function openRequest(page, path) {
  await page.goto("./api-reference/" + path + "/");
  await expect(
    page.getByRole("button", { name: /^Request language:/ }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "Try it" }).click();
  return page.getByRole("dialog");
}

async function pick(field, value) {
  await field.click();
  await field.page().getByRole("option", { name: value, exact: true }).click();
  await expect(field).toHaveText(value);
}

test("Try it sends a direct read, shows a real failure and supports a new lookup", async ({
  page,
}) => {
  const dialog = await openRequest(page, "models/get-model");
  const model = dialog.getByLabel(/^upstream_id/);
  const send = dialog.getByRole("button", { name: "Send request" });
  const provider = dialog.getByLabel(/^provider/);
  await expect(provider).toHaveValue("");
  await expect(model).toHaveValue("");
  await send.click();
  await expect(provider).toBeFocused();
  await provider.fill("cerebras");
  await model.fill("unknown");
  await send.click();
  await expect(dialog).toContainText("HTTP 404");
  await expect(dialog).toContainText("No matching provider and upstream ID");
  await dialog.getByRole("link", { name: "Open response" }).focus();
  await page.keyboard.press("Tab");
  await expect(dialog.getByRole("button", { name: "Reset" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(send).toBeFocused();
  await provider.fill("fireworks");
  await model.fill("accounts/fireworks/models/glm-5p3");
  await send.click();
  await expect(dialog).toContainText("HTTP 200");
  await expect(
    dialog.getByRole("link", { name: "Open response" }),
  ).toHaveAttribute(
    "href",
    "http://127.0.0.1:8114/v1/model?provider=fireworks&upstream_id=accounts%2Ffireworks%2Fmodels%2Fglm-5p3",
  );
  await expect(dialog.locator("pre")).toContainText('"GLM 5.3"');
  await dialog.getByRole("link", { name: "Open response" }).focus();
  await page.keyboard.press("Tab");
  const response = dialog.locator("pre");
  await expect(response).toBeFocused();
  await page.keyboard.press("End");
  await expect
    .poll(() => response.evaluate((el) => el.scrollTop))
    .toBeGreaterThan(0);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Try it" })).toBeFocused();
  await page.getByRole("button", { name: "Try it" }).click();
  await expect(provider).toHaveValue("");
  await expect(model).toHaveValue("");
});

test("comparison takes one ID per line and responds to invalid input on a phone", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 660 });
  const dialog = await openRequest(page, "models/compare-models");
  const ids = dialog.getByLabel(/^ids/);
  const send = dialog.getByRole("button", { name: "Send request" });
  await expect(ids).toHaveValue("");
  await ids.fill("cerebras/inkling-2-small");
  await send.click();
  await expect(ids).toBeFocused();
  await expect(dialog.getByRole("link")).toHaveCount(0);
  await ids.fill("a\nb\nc\nd\ne\nf");
  await send.click();
  await expect(ids).toBeFocused();
  await expect(dialog.getByRole("link")).toHaveCount(0);
  await ids.fill("invalid-id\ncerebras/inkling-2-small");
  await send.click();
  await expect(dialog).toContainText("HTTP 404");
  await dialog.getByRole("button", { name: "Parameters", exact: true }).click();
  await ids.fill("cerebras/gpt-oss-120b\n\n cerebras/inkling-2-small ");
  await send.click();
  await expect(dialog).toContainText("HTTP 200");
  await expect(dialog.getByRole("link")).toHaveAttribute(
    "href",
    /ids=cerebras%2Fgpt-oss-120b&ids=cerebras%2Finkling-2-small$/,
  );
  await expect(dialog.getByText("HTTP 200")).toBeInViewport();
  await expect(send).toBeInViewport();
  await dialog.getByRole("button", { name: "Close" }).click();
  await expect(dialog).toHaveCount(0);
});

test("unused optional filters stay out of the live request", async ({
  page,
}) => {
  const dialog = await openRequest(page, "models/list-changes");
  for (const name of ["provider", "upstream_id", "limit"]) {
    await expect(dialog.getByLabel(new RegExp("^" + name))).toHaveValue("");
  }
  await dialog.getByRole("button", { name: "Send request" }).click();
  await expect(dialog).toContainText("HTTP 200");
  await expect(
    dialog.getByRole("link", { name: "Open response" }),
  ).toHaveAttribute("href", "http://127.0.0.1:8114/v1/changes");
});

test("a large response is bounded and the full file remains available", async ({
  page,
}) => {
  const dialog = await openRequest(page, "downloads/download-catalog");
  await page.route("**/v1/catalog.json", (route) =>
    route.fulfill({ json: { models: ["x".repeat(70000)] } }),
  );
  await dialog.getByRole("button", { name: "Send request" }).click();
  await expect(dialog).toContainText("Preview truncated");
  await expect(
    dialog.getByRole("link", { name: "Open response" }),
  ).toHaveAttribute("href", /\/v1\/catalog\.json$/);
});

test("a disconnected request can be retried", async ({ page }) => {
  const dialog = await openRequest(page, "providers/get-provider");
  const provider = dialog.getByLabel(/^provider/);
  await expect(provider).toHaveValue("");
  await provider.fill("cerebras");
  const send = dialog.getByRole("button", { name: "Send request" });
  await page.route("**/v1/providers/cerebras.json", (route) => route.abort(), {
    times: 1,
  });
  await send.click();
  await expect(dialog).toContainText("Could not reach the API");
  await send.click();
  await expect(dialog).toContainText("HTTP 200");
  await expect(dialog).toContainText("Inkling 2 Small");
});

test("the rate limit response explains when to retry a lookup", async ({
  page,
}) => {
  const dialog = await openRequest(page, "models/get-model");
  await dialog.getByLabel(/^provider/).fill("cerebras");
  await dialog.getByLabel(/^upstream_id/).fill("inkling-2-small");
  let retryAfter = "8";
  await page.route("**/v1/model?**", (route) =>
    route.fulfill({
      status: 429,
      headers: {
        "retry-after": retryAfter,
        "access-control-expose-headers": "Retry-After",
      },
      json: { detail: "Too many requests" },
    }),
  );
  const send = dialog.getByRole("button", { name: "Send request" });
  await send.click();
  await expect(dialog).toContainText("HTTP 429");
  await expect(
    dialog.getByText("Retry-After: 8 seconds", { exact: true }),
  ).toBeVisible();
  retryAfter = "1";
  await send.click();
  await expect(
    dialog.getByText("Retry-After: 1 second", { exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  const example = page.getByRole("region", { name: "Response example" });
  await example.getByRole("button", { name: "429" }).click();
  await expect(example).toContainText("Too many requests");
  const response = page.getByRole("region", { name: "Response", exact: true });
  await expect(
    response.getByText("Retry-After", { exact: true }),
  ).toBeVisible();
});

test("Try it offers the API choices, validates limits and sends explicit false and UTC", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 660 });
  const dialog = await openRequest(page, "models/list-changes");
  const kind = dialog.getByRole("combobox", { name: /^kind/ });
  await expect(kind).toHaveText("Not set");
  await pick(kind, "price");
  const compact = dialog.getByRole("combobox", { name: /^compact/ });
  await pick(compact, "false");
  const since = dialog.getByLabel(/^since.*UTC/);
  await expect(since).toHaveAttribute("placeholder", "YYYY-MM-DD HH:mm[:ss]");
  await since.fill("2025-04-12T09:30:15");
  const limit = dialog.getByRole("spinbutton", { name: /^limit/ });
  const send = dialog.getByRole("button", { name: "Send request" });
  for (const invalid of ["0", "1.5", "51"]) {
    await limit.fill(invalid);
    await send.click();
    await expect(limit).toBeFocused();
    await expect(dialog.getByRole("link")).toHaveCount(0);
  }
  await limit.fill("1");
  await send.click();
  await expect(dialog).toContainText("HTTP 200");
  const url = new URL(await dialog.getByRole("link").getAttribute("href"));
  expect(Object.fromEntries(url.searchParams)).toEqual({
    kind: "price",
    compact: "false",
    limit: "1",
    since: "2025-04-12T09:30:15Z",
  });
  expect(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
    true,
  );
});

test("Try it distinguishes fractional quantities, integer counts and optional booleans", async ({
  page,
}) => {
  const dialog = await openRequest(page, "models/estimate-cost");
  await dialog.getByLabel(/^provider/).fill("cerebras");
  await dialog.getByLabel(/^upstream_id/).fill("inkling-2-small");
  const seconds = dialog.getByRole("spinbutton", { name: /^video_seconds/ });
  await expect(seconds).toHaveAttribute("step", "any");
  await seconds.fill("0.125");
  await dialog.getByRole("spinbutton", { name: /^input_tokens/ }).fill("0");
  await pick(dialog.getByRole("combobox", { name: /^batch/ }), "true");
  await pick(dialog.getByRole("combobox", { name: /^thinking/ }), "false");
  await dialog.getByRole("button", { name: "Send request" }).click();
  const response = dialog.getByRole("link", { name: "Open response" });
  await expect(response).toBeVisible();
  const url = new URL(await response.getAttribute("href"));
  expect(Object.fromEntries(url.searchParams)).toEqual({
    provider: "cerebras",
    upstream_id: "inkling-2-small",
    video_seconds: "0.125",
    input_tokens: "0",
    batch: "true",
    thinking: "false",
  });
});

test("Try it validates whole image tiles and quotes both sides of a stepped request", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  const dialog = await openRequest(page, "models/estimate-cost");
  await dialog.getByLabel(/^provider/).fill("cloudflare-workers-ai");
  await dialog
    .getByLabel(/^upstream_id/)
    .fill("@cf/black-forest-labs/flux-2-dev");
  const tiles = dialog.getByRole("spinbutton", { name: /^output_tiles/ });
  const send = dialog.getByRole("button", { name: "Send request" });
  await tiles.fill("1.5");
  await send.click();
  await expect(tiles).toBeFocused();
  await expect(dialog.getByRole("link", { name: "Open response" })).toHaveCount(
    0,
  );
  await tiles.fill("4");
  await dialog.getByRole("spinbutton", { name: /^input_tiles/ }).fill("2");
  await dialog.getByRole("spinbutton", { name: /^diffusion_steps/ }).fill("4");
  await dialog.getByRole("spinbutton", { name: /^requests/ }).fill("3");
  await send.click();
  await expect(dialog).toContainText("HTTP 200");
  const result = JSON.parse(await dialog.locator("pre").innerText());
  expect(Number(result.total)).toBe(0.02472);
  expect(
    result.lines.map((line) => [line.component, Number(line.units)]),
  ).toEqual([
    ["output_tile_steps", 48],
    ["input_tile_steps", 24],
  ]);
  expect(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
    true,
  );
});

test("Try it preserves repeated nullable query parameters and keeps empty choices out", async ({
  page,
}) => {
  const dialog = await openRequest(page, "downloads/download-catalog");
  const types = dialog.getByRole("textbox", { name: /^type/ });
  await expect(types).toHaveJSProperty("tagName", "TEXTAREA");
  await types.fill("chat\n\n image ");
  await dialog.getByRole("button", { name: "Send request" }).click();
  await expect(dialog.getByRole("link")).toHaveAttribute(
    "href",
    /\?type=chat&type=image$/,
  );
});

test("Try it keeps search, enum and nullable integer constraints together", async ({
  page,
}) => {
  const dialog = await openRequest(page, "models/browse-catalog");
  await expect(
    dialog.getByRole("searchbox", { name: "q", exact: true }),
  ).toHaveAttribute("maxlength", "512");
  await pick(dialog.getByRole("combobox", { name: /^sort/ }), "Provider");
  await pick(dialog.getByRole("combobox", { name: /^status/ }), "active");
  await dialog.getByRole("spinbutton", { name: /^min_context/ }).fill("1");
  await dialog.getByRole("button", { name: "Send request" }).click();
  await expect(dialog).toContainText("HTTP 200");
  const url = new URL(await dialog.getByRole("link").getAttribute("href"));
  expect(Object.fromEntries(url.searchParams)).toEqual({
    sort: "Provider",
    status: "active",
    min_context: "1",
  });
});

test("the custom menus and UTC calendar work inside Try it without closing the dialog", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 760 });
  const dialog = await openRequest(page, "models/list-changes");
  await expect(
    dialog.locator(
      'select, input[type="datetime-local"], input[type="date"], input[type="time"]',
    ),
  ).toHaveCount(0);
  const kind = dialog.getByRole("combobox", { name: /^kind/ });
  await expect(kind).toHaveText("Not set");
  await kind.press("Enter");
  await expect(
    dialog.getByRole("option", { name: "price", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(kind).toHaveText("listed");
  await expect(kind).toBeFocused();
  await kind.click();
  await page.keyboard.press("Escape");
  await expect(kind).toBeFocused();
  const time = dialog.getByLabel(/^since.*UTC/);
  await time.fill("2027-02-29 12:23");
  const send = dialog.getByRole("button", { name: "Send request" });
  await send.click();
  await expect(time).toBeFocused();
  await expect(dialog.getByRole("alert")).toContainText("UTC");
  await time.fill("2028-02-28 12:23");
  const open = dialog.getByRole("button", { name: "Choose date and time" });
  await open.click();
  const day = page.getByRole("button", { name: "February 28, 2028" });
  await expect(day).toBeFocused();
  await day.press("ArrowRight");
  await page.keyboard.press("Enter");
  await page.getByRole("combobox", { name: "Hour" }).click();
  await page.getByRole("option", { name: "07", exact: true }).click();
  await page.getByRole("button", { name: "Done" }).click();
  await expect(open).toBeFocused();
  await expect(time).toHaveValue("2028-02-29 07:23");
  await open.click();
  await page.getByRole("button", { name: "Clear" }).click();
  await expect(time).toHaveValue("");
  await expect(dialog).toBeVisible();
});

test("the response is visible beside the editable request and copies only its body", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["clipboard-write", "clipboard-read"]);
  const dialog = await openRequest(page, "models/get-model");
  const model = dialog.getByLabel(/^upstream_id/);
  await dialog.getByLabel(/^provider/).fill("cerebras");
  await model.fill("inkling-2-small");
  await dialog.getByRole("button", { name: "Send request" }).click();
  const response = dialog.getByRole("region", {
    name: "Response",
    exact: true,
  });
  await expect(response.getByText("HTTP 200")).toBeInViewport();
  await expect(model).toBeInViewport();
  await expect(
    dialog.getByRole("group", { name: "Request view" }),
  ).toBeHidden();
  const send = dialog.getByRole("button", { name: "Send request" });
  await expect(send).not.toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  const field = await model.boundingBox();
  expect((await response.boundingBox()).x).toBeGreaterThanOrEqual(
    field.x + field.width,
  );
  await expect(response.locator("pre .token.property").first()).toBeVisible();
  await response.getByRole("button", { name: "Copy response" }).click();
  const clipboard = await page.evaluate(() => navigator.clipboard.readText());
  expect(JSON.parse(clipboard).models[0].provider).toBe("cerebras");
  await expect(response).toContainText("Copied");
  await model.fill("unknown");
  await dialog.getByRole("button", { name: "Send request" }).click();
  await expect(response.getByText("HTTP 404")).toBeVisible();
  await expect(response).not.toContainText("inkling-2-small");
});

test("a phone opens the received body and returns to the same parameters", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 610 });
  const dialog = await openRequest(page, "models/list-changes");
  const provider = dialog.getByLabel(/^provider/);
  await provider.fill("cerebras");
  await dialog.getByRole("button", { name: "Send request" }).click();
  await expect(dialog.getByText("HTTP 200")).toBeInViewport();
  await expect(dialog.locator("pre")).toBeInViewport();
  await dialog.getByRole("button", { name: "Parameters", exact: true }).click();
  await expect(provider).toHaveValue("cerebras");
  await expect(provider).toBeInViewport();
  await dialog.getByRole("button", { name: "Response", exact: true }).click();
  await expect(dialog.getByText("HTTP 200")).toBeInViewport();
  expect(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
    true,
  );
});

test("filtering a long request keeps values, reveals invalid fields and resets all controls", async ({
  page,
}) => {
  const dialog = await openRequest(page, "models/estimate-cost");
  const filter = dialog.getByRole("searchbox", { name: "Filter parameters" });
  const provider = dialog.getByLabel(/^provider/);
  const send = dialog.getByRole("button", { name: "Send request" });
  await filter.fill("none_like_this");
  await expect(dialog.getByText("No matching parameters")).toBeVisible();
  await send.click();
  await expect(provider).toBeFocused();
  await expect(filter).toHaveValue("");
  await provider.fill("cerebras");
  await dialog.getByLabel(/^upstream_id/).fill("inkling-2-small");
  await filter.fill("TokenS");
  await dialog.getByRole("spinbutton", { name: /^input_tokens/ }).fill("0");
  await filter.fill("thinking");
  await pick(dialog.getByRole("combobox", { name: /^thinking/ }), "false");
  await send.click();
  const response = dialog.getByRole("link", { name: "Open response" });
  await expect(response).toBeVisible();
  expect(
    Object.fromEntries(
      new URL(await response.getAttribute("href")).searchParams,
    ),
  ).toEqual({
    provider: "cerebras",
    upstream_id: "inkling-2-small",
    input_tokens: "0",
    thinking: "false",
  });
  await dialog.getByRole("button", { name: "Clear parameter filter" }).click();
  await expect(provider).toHaveValue("cerebras");
  await dialog.getByRole("button", { name: "Reset" }).click();
  await expect(response).toHaveCount(0);
  await expect(provider).toHaveValue("");
  await expect(dialog.getByRole("combobox", { name: /^thinking/ })).toHaveText(
    "Not set",
  );
});

test("the RSS reader shows formatted XML and supports copying without the clipboard API", async ({
  page,
}) => {
  await page.addInitScript(() =>
    Object.defineProperty(navigator, "clipboard", { value: undefined }),
  );
  const dialog = await openRequest(page, "models/subscribe-to-changes");
  await dialog.getByLabel(/^provider/).fill("cerebras");
  await dialog.getByRole("button", { name: "Send request" }).click();
  await expect(dialog.getByText("XML", { exact: true })).toBeVisible();
  await expect(dialog.locator("pre .token.tag").first()).toBeVisible();
  await expect(dialog.locator("pre")).toContainText("<rss");
  await dialog.getByRole("button", { name: "Copy response" }).click();
  await expect(dialog.getByText("Copied")).toBeVisible();
});

test("a parameterless endpoint can be resent after reading the result", async ({
  page,
}) => {
  const dialog = await openRequest(page, "downloads/get-catalog-schema");
  await expect(
    dialog.getByText("This request has no parameters."),
  ).toBeVisible();
  const send = dialog.getByRole("button", { name: "Send request" });
  await send.click();
  await expect(dialog.getByText("HTTP 200")).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Reset" })).toHaveCount(0);
  const sent = page.waitForResponse(
    (r) => r.url().includes("/v1/") && r.status() === 200,
  );
  await send.click();
  await sent;
});

test("Try it loads its field styles when the dialog opens", async ({
  page,
}) => {
  await page.goto("./api-reference/models/list-changes/");
  const trigger = page.getByRole("button", { name: "Try it" });
  await expect(trigger).toBeEnabled();
  const loaded = () =>
    page.evaluate(() =>
      [...document.styleSheets].some((sheet) =>
        [...sheet.cssRules].some((rule) =>
          rule.selectorText?.includes(".api-console"),
        ),
      ),
    );
  expect(await loaded()).toBe(false);
  await trigger.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  expect(await loaded()).toBe(true);
  await expect(dialog.getByRole("combobox", { name: "kind" })).toHaveCSS(
    "height",
    "40px",
  );
});
