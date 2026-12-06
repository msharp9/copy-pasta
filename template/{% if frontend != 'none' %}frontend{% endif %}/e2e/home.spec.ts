import { expect, test } from "@playwright/test";

import { siteName } from "../lib/site";

test("home page loads", async ({ page }) => {
  await page.goto("/");

  await expect(page).toHaveTitle(siteName);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(siteName);
});
