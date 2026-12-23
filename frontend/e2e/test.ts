import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Page } from "@playwright/test";
import { FakeApi } from "../src/testing/fake-api";
import { TOMORROW } from "../src/testing/fixtures";

type Fixtures = {
  hasDemo: boolean;
  api: FakeApi;
  quietConsole: undefined;
};

export const test = base.extend<Fixtures>({
  hasDemo: [true, { option: true }],

  api: [
    async ({ hasDemo, page }, use) => {
      const api = new FakeApi();
      await page.route("**/v1/**", async (route) => {
        const request = route.request();
        const { body, status } = api.answer(
          request.method(),
          request.url(),
          request.postDataJSON(),
        );
        await route.fulfill({ status, json: body });
      });
      if (hasDemo) {
        await page.addInitScript((ends) => localStorage.setItem("demo-ends", ends), TOMORROW);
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
        const isNews = (!url || url.startsWith(baseURL ?? "")) && !refused.has(url);
        if (["error", "warning"].includes(message.type()) && isNews) {
          errors.push(message.text());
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
