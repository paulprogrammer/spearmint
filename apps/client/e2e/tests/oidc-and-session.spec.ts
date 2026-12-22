import { expect, test } from "@playwright/test";

test.describe("OIDC login, HttpOnly session cookie, and logout", () => {
  test("signs in via OIDC redirect, keeps session cookie HttpOnly, and revokes on logout", async ({
    page,
    context,
  }) => {
    // 1. Start at /auth/login and click SSO button (triggers real redirect to mock IdP -> /auth/oidc -> callback)
    await page.goto("/auth/login");
    await expect(page.getByTestId("sso-login-btn")).toBeVisible();
    await page.getByTestId("sso-login-btn").click();

    // 2. External user (Alice) lands on /portal via HttpOnly Set-Cookie
    await expect(page).toHaveURL(/\/portal/, { timeout: 15_000 });

    // 3. Prove the session cookie is HttpOnly and zero tokens exist in JS-accessible storage
    const cookies = await context.cookies();
    const sessionCookie = cookies.find((c) => c.name === "session");
    expect(sessionCookie).toBeTruthy();
    expect(sessionCookie?.httpOnly).toBe(true);

    const jsCookie = await page.evaluate(() => document.cookie);
    expect(jsCookie).not.toContain("session=");
    const lsToken = await page.evaluate(() =>
      window.localStorage.getItem("spearmint_session_token")
    );
    expect(lsToken).toBeNull();

    // 4. Open AccountDropdown and click Log out
    await page.getByTestId("account-menu-trigger").click();
    await page.getByTestId("logout-btn").click();

    // 5. Redirected to /auth/login and HttpOnly cookie cleared
    await expect(page).toHaveURL(/\/auth\/login/, { timeout: 15_000 });
    const afterCookies = await context.cookies();
    const remaining = afterCookies.find((c) => c.name === "session" && c.value);
    expect(remaining).toBeUndefined();

    // 6. Revisiting /portal bounces back to /auth/login
    await page.goto("/portal");
    await expect(page).toHaveURL(/\/auth\/login/, { timeout: 15_000 });

    // 7. Public tickets page shows unauthenticated CTA
    await page.goto("/public-tickets");
    await expect(page.getByText("Sign In to Submit")).toBeVisible();
  });
});
