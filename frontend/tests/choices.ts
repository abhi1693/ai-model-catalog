import type { Page } from "@playwright/test";
import { expect } from "./fixtures";

export async function chooseOption(page: Page, name: string, option: string) {
  const picker = page.getByRole("combobox", { name, exact: true });
  await picker.click();
  const menu = page.getByRole("listbox");
  await menu.getByRole("option", { name: option, exact: true }).click();
  await expect(picker).toHaveText(option);
  await expect(menu).toBeHidden();
}
