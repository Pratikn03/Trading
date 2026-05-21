import { test, expect } from "@playwright/test";

test("login screen renders without marketing surface", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Operator login" })).toBeVisible();
  await expect(page.getByLabel("Username")).toBeVisible();
  await expect(page.getByLabel("Password")).toBeVisible();
});
