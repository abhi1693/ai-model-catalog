const { test, expect } = require("./coverage.cjs");

async function openRequest(page, path) {
  await page.goto("./api-reference/" + path + "/");
  await expect(
    page.getByRole("button", { name: /^Request language:/ }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "Try it" }).click();
  return page.getByRole("dialog");
}

test("Try it sends a direct read, shows a real failure and supports a new lookup", async ({
  page,
}) => {
  const dialog = await openRequest(page, "models/get-model");
  const model = dialog.getByLabel(/^upstream_id/);
  const send = dialog.getByRole("button", { name: "Send request" });
  await expect(model).toHaveValue("inkling-2-small");
  await model.fill("unknown");
  await send.click();
  await expect(dialog).toContainText("HTTP 404");
  await expect(dialog).toContainText("No matching provider and upstream ID");
  await dialog.getByRole("link", { name: "Open response" }).focus();
  await page.keyboard.press("Tab");
  await expect(send).toBeFocused();
  await dialog.getByLabel(/^provider/).fill("fireworks");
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
});

test("comparison takes one ID per line and responds to invalid input on a phone", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 660 });
  const dialog = await openRequest(page, "models/compare-models");
  const ids = dialog.getByLabel(/^ids/);
  const send = dialog.getByRole("button", { name: "Send request" });
  await ids.fill("cerebras/inkling-2-small");
  await send.click();
  await expect(dialog).toContainText("HTTP 422");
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
