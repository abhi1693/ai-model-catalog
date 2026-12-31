import { chooseOption } from "./choices";
import { expect, test } from "./fixtures";

test("the estimate form uses app controls and validates quantities and required routes", async ({
  page,
}) => {
  await page.goto("/models/huggingface/sample/rapid");
  await page.getByRole("button", { name: "Estimate cost" }).click();
  const form = page.getByRole("form", { name: "Usage per request" });
  const route = form.getByRole("combobox", { name: "Route" });
  await expect(form.locator("select, input[type=datetime-local]")).toHaveCount(
    0,
  );
  const submit = form.getByRole("button", { name: "Calculate" });
  await submit.click();
  await expect(form.getByRole("alert")).toHaveText("Select a route.");
  await expect(route).toBeFocused();
  await route.press("Enter");
  const cloud = page.getByRole("option", { name: "cloud", exact: true });
  await expect(cloud).toBeVisible();
  await route.press("Escape");
  await expect(cloud).toBeHidden();
  await expect(route).toBeFocused();
  await route.press("Enter");
  await cloud.click();
  await expect(form.getByRole("alert")).toHaveCount(0);
  const count = form.getByRole("spinbutton", { name: "Requests", exact: true });
  await count.fill("0");
  await submit.click();
  await expect(form.getByRole("alert")).toContainText("1");
  await expect(count).toBeFocused();
  await count.fill("2");
  await expect(form.getByRole("alert")).toHaveCount(0);
  await submit.click();
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toBeVisible();
});

test("the UTC picker works by keyboard, rejects invalid dates and can return to now", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/models/openai/example-a");
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await page.getByRole("button", { name: "Cache and usage" }).click();
  const time = page.getByRole("textbox", { name: "Execution time (UTC)" });
  await expect(time).toBeVisible();
  await time.fill("2027-02-29 08:15");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(time).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByRole("form").getByRole("alert")).toContainText(
    "YYYY-MM-DD",
  );
  await time.fill("2028-02-28 08:15");
  const trigger = page.getByRole("button", { name: "Choose date and time" });
  await trigger.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Choose date and time" });
  await expect(dialog).toBeVisible();
  const day = dialog.getByRole("button", { name: "February 28, 2028" });
  await expect(day).toBeFocused();
  await day.press("ArrowRight");
  const leap = dialog.getByRole("button", { name: "February 29, 2028" });
  await expect(leap).toBeFocused();
  await leap.press("Enter");
  await dialog.getByRole("button", { name: "Done" }).click();
  await expect(time).toHaveValue("2028-02-29 08:15");
  await expect(trigger).toBeFocused();
  await trigger.click();
  await dialog.getByRole("button", { name: "Clear" }).click();
  await expect(time).toHaveValue("");
  await expect(dialog).toHaveCount(0);
});

test("clearing a search returns focus to its input", async ({ page }) => {
  await page.goto("/");
  const input = page.getByRole("searchbox");
  await input.fill("inkling");
  const clear = page.getByRole("button", { name: "Clear search", exact: true });
  await clear.click();
  await expect(input).toBeFocused();
  await expect(input).toHaveValue("");
  await expect(clear).toHaveCount(0);
});

test.describe("before hydration", () => {
  test.use({ javaScriptEnabled: false });
  test("route choices still submit the selected upstream ID without scripts", async ({
    page,
  }) => {
    await page.goto("/models/huggingface/sample/rapid");
    await page.getByRole("button", { name: "Estimate cost" }).click();
    await page.getByRole("radio", { name: "cloud", exact: true }).check();
    await page.getByRole("button", { name: "Calculate" }).click();
    await expect(page).toHaveURL(/\/v1\/estimate\?/);
    expect(new URL(page.url()).searchParams.get("route")).toBe("cloud");
    await expect(page.locator("body")).toContainText('"total"');
  });
});
test("route and time popups stay inside the comparison and Escape closes only the current popup", async ({
  page,
}) => {
  await page.goto("/");
  for (const id of ["cerebras/inkling-2-small", "huggingface/sample/rapid"]) {
    await page.getByRole("searchbox").fill(id);
    await page
      .getByRole("row")
      .filter({ has: page.locator('a[href="/models/' + id + '"]') })
      .getByRole("button", { name: "Add to comparison" })
      .click();
  }
  const trigger = page.getByRole("button", { name: "Compare 2 models" });
  await trigger.click();
  const compare = page.getByRole("dialog", { name: "Compare models" });
  await compare.getByRole("button", { name: "Estimate cost" }).click();
  const routes = compare.getByRole("combobox", { name: /route$/i });
  await routes.click();
  await expect(
    compare.getByRole("option", { name: "cloud", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(routes).toBeFocused();
  await routes.click();
  await compare.getByRole("option", { name: "cloud", exact: true }).click();
  await compare
    .getByRole("button", { name: /Execution time|Cache and usage/ })
    .click();
  const date = compare.getByRole("textbox", { name: "Execution time (UTC)" });
  await date.fill("2028-03-31 18:57");
  const calendar = compare.getByRole("button", {
    name: "Choose date and time",
  });
  await calendar.click();
  const popup = compare.getByRole("dialog", { name: "Choose date and time" });
  await expect(popup).toBeVisible();
  await page.keyboard.press("PageUp");
  await expect(
    popup.getByRole("button", { name: "February 29, 2028" }),
  ).toBeFocused();
  await page.keyboard.press("PageDown");
  await page.keyboard.press("Home");
  await page.keyboard.press("End");
  await expect(
    popup.getByRole("button", { name: "April 1, 2028" }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await chooseOption(page, "Hour", "04");
  await chooseOption(page, "Minute", "06");
  await expect(date).toHaveValue("2028-04-01 04:06");
  await page.keyboard.press("Escape");
  await expect(popup).toBeHidden();
  await expect(calendar).toBeFocused();
  await compare.getByRole("button", { name: "Calculate" }).click();
  await expect(
    compare.getByRole("region", { name: "Cost breakdown" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(compare).toHaveCount(0);
  await expect(trigger).toBeFocused();
});

test("the estimator activates on demand and preserves quantities, route and time on reopening", async ({
  page,
}) => {
  await page.goto("/models/huggingface/sample/rapid");
  const toggle = page.getByRole("button", { name: "Estimate cost" });
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  const actions = page.getByRole("region", { name: "Price sources" });
  await expect(
    actions.getByRole("combobox", { includeHidden: true }),
  ).toHaveCount(0);
  const calendar = actions.getByRole("button", {
    name: "Choose date and time",
    includeHidden: true,
  });
  await expect(calendar).toHaveCount(0);
  await toggle.click();
  await chooseOption(page, "Route", "cloud");
  const requests = actions.getByRole("spinbutton", {
    name: "Requests",
    exact: true,
  });
  await requests.fill("7");
  await expect(calendar).toHaveCount(0);
  const advanced = actions.getByRole("button", {
    name: /Cache and usage|^Execution time$/,
  });
  await advanced.click();
  const time = actions.getByRole("textbox", { name: "Execution time (UTC)" });
  await time.fill("2028-02-29 02:30");
  await advanced.click();
  await toggle.click();
  await toggle.click();
  await expect(actions.getByRole("combobox", { name: "Route" })).toHaveText(
    "cloud",
  );
  await expect(requests).toHaveValue("7");
  await advanced.click();
  await expect(time).toHaveValue("2028-02-29 02:30");
});

test("collapsing the time options cannot silently turn an invalid date into a current quote", async ({
  page,
}) => {
  await page.goto("/models/openai/example-a");
  await page.getByRole("button", { name: "Estimate cost" }).click();
  const advanced = page.getByRole("button", { name: "Cache and usage" });
  await advanced.click();
  const time = page.getByRole("textbox", { name: "Execution time (UTC)" });
  await time.fill("2027-02-29 12:00");
  await advanced.click();
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(time).toBeFocused();
  await expect(time).toHaveAttribute("aria-invalid", "true");
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toHaveCount(0);
  await time.clear();
  await advanced.click();
  await expect(time).toBeHidden();
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toBeVisible();
});
