import { expect, test } from "./fixtures";

test("tag management is opt-in and initializes once across app navigation", async ({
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

  await page.goto("http://127.0.0.1:3001/");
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
