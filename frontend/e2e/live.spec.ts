import { expect, test } from "@playwright/test";
import { mainHeading } from "./test";

test.skip(!process.env.PAGE_URL, "This needs a deployed environment.");
test.skip(
  ({ browserName, isMobile }) => isMobile || browserName !== "chromium",
  "One demo account is enough.",
);

test("a visitor gets a demo account and Stripe's payment page", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Try the demo" }).click();
  await expect(mainHeading(page)).toHaveText("You're on the Free plan", { timeout: 15_000 });

  await page.reload();
  await expect(mainHeading(page)).toHaveText("You're on the Free plan", { timeout: 15_000 });

  await page.getByRole("button", { name: "Try 7 days for free" }).click();
  await page.waitForURL("https://checkout.stripe.com/**", { timeout: 15_000 });
});
