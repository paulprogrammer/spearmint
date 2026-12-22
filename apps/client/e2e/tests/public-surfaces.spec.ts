import { expect, test } from "@playwright/test";

test.describe("Public unauthenticated surfaces", () => {
  test("renders published KB articles and public tickets without auth", async ({ page }) => {
    await page.goto("/kb");
    await expect(page.getByText("Getting Started with Spearmint")).toBeVisible({ timeout: 15_000 });

    await page.goto("/public-tickets");
    await expect(page.getByText("Sign In to Submit")).toBeVisible({ timeout: 15_000 });
  });
});
