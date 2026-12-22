import { expect, test } from "@playwright/test";

test.describe("Portal ticket creation and conversation lifecycle", () => {
  test("creates a ticket in /portal/new and posts a comment in TicketDetails", async ({
    page,
  }) => {
    // 1. Authenticate via real OIDC flow
    await page.goto("/auth/login");
    await page.getByTestId("sso-login-btn").click();
    await expect(page).toHaveURL(/\/portal/, { timeout: 15_000 });

    // 2. Navigate to /portal/new and submit a ticket
    const uniqueSubject = `Playwright VPN outage ${Date.now()}`;
    await page.goto("/portal/new");
    await expect(page.getByRole("heading", { name: "Submit a Ticket" })).toBeVisible();

    await page.getByLabel("Subject").fill(uniqueSubject);
    await page.getByLabel("Description of Issue").fill("Unable to reach corp gateway from remote office.");
    await page.getByRole("button", { name: "Submit Ticket" }).click();

    await expect(page.getByText("Ticket Submitted")).toBeVisible({ timeout: 15_000 });

    // 3. Open the newly created ticket from /portal/issues
    await page.goto("/portal/issues");
    await expect(page.getByText(uniqueSubject)).toBeVisible({ timeout: 15_000 });
    await page.getByText(uniqueSubject).click();

    // 4. Verify decomposed TicketDetails renders and post a comment via CommentComposer
    await expect(page).toHaveURL(/\/portal\/issue\//, { timeout: 15_000 });
    const commentText = `Gateway logs attached from Playwright ${Date.now()}`;
    const composer = page.getByPlaceholder("Write a message");
    await expect(composer).toBeVisible({ timeout: 15_000 });
    await composer.fill(commentText);
    await page.getByRole("button", { name: "Send" }).click();

    // 5. Verify comment appears in MessageList and textarea clears
    await expect(page.getByText(commentText)).toBeVisible({ timeout: 15_000 });
    await expect(composer).toHaveValue("");
  });
});
