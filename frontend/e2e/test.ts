import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Page } from "@playwright/test";
import { FakeApi, LOGOUT_PAGE } from "../src/testing/fake-api";
import { TOMORROW } from "../src/testing/fixtures";

const LEFT_BEFORE_IT_LOADED = "status=2152398850";

type Fixtures = {
  hasDemo: boolean;
  isOperator: boolean;
  api: FakeApi;
  quietConsole: undefined;
};

export const test = base.extend<Fixtures>({
  hasDemo: [true, { option: true }],
  isOperator: [false, { option: true }],

  api: [
    async ({ baseURL, context, hasDemo, isOperator }, use) => {
      const api = Object.assign(new FakeApi(), { signedIn: hasDemo, isOperator });
      await context.route("**/v1/**", async (route) => {
        const request = route.request();
        await api.wait(request.method(), request.url());
        const { body, status } = api.answer(
          request.method(),
          request.url(),
          request.postDataJSON(),
          await request.headerValue("Authorization"),
        );
        await route.fulfill(body === null ? { status } : { status, json: body });
      });
      await context.route(LOGOUT_PAGE, (route) =>
        route.fulfill({
          contentType: "text/html",
          body: `<script>location.replace("${baseURL}/operator")</script>`,
        }),
      );
      if (hasDemo) {
        await context.addInitScript((ends) => localStorage.setItem("demo-ends", ends), TOMORROW);
      }
      if (isOperator) {
        await context.addInitScript(
          (ends) => localStorage.setItem("operator-ends", ends),
          TOMORROW,
        );
      }
      await use(api);
    },
    { auto: true },
  ],

  quietConsole: [
    async ({ baseURL, page }, use) => {
      const errors: string[] = [];
      const refused = new Set<string>();
      page.on("response", (response) => {
        if (!response.ok()) {
          refused.add(response.url());
        }
      });
      page.on("pageerror", (error) => errors.push(error.message));
      page.on("console", (message) => {
        const { url } = message.location();
        const text = message.text();
        const isKnown = refused.has(url) || text.includes(LEFT_BEFORE_IT_LOADED);
        const isOurs = !url || url.startsWith(baseURL ?? "");
        if (["error", "warning"].includes(message.type()) && isOurs && !isKnown) {
          errors.push(text);
        }
      });
      await use(undefined);
      expect(errors).toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

const RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];

export async function expectAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page }).withTags(RULES).analyze();
  const found = violations.map(({ id, nodes }) => [id, ...nodes.map(({ html }) => html)]);
  expect(found).toEqual([]);
}

export async function expectNoSidewaysScroll(page: Page) {
  const hidden = await page.evaluate(() => {
    const { clientWidth, scrollWidth } = document.documentElement;
    return scrollWidth - clientWidth;
  });
  expect(hidden).toBe(0);
}

export const mainHeading = (page: Page) => page.getByRole("heading", { level: 1 });

export const chatButton = (page: Page) => page.getByRole("button", { name: "Ask about your bill" });

export const chatOn = (page: Page) => page.getByRole("dialog", { name: "Ask about your bill" });

export async function openChat(page: Page) {
  await chatButton(page).click();
  await expect(chatOn(page)).toHaveCSS("opacity", "1");
}
