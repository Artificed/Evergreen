import { screen, within } from "@testing-library/dom";
import { describe, expect, it } from "vitest";
import { button, heading, link } from "@/testing/find";
import { makeHealth, TROUBLED } from "@/testing/health";
import { openPage } from "@/testing/open-page";

const HEALTH = "/health";

describe("the health page", () => {
  it("is one step away from every page", async () => {
    const { user } = openPage("/", { health: makeHealth(), signedIn: false });
    await user.click(await link("Health of the site"));
    expect(await heading("Everything works")).toHaveFocus();
    expect(document.title).toBe("Health of the site - Evergreen");
  });

  it("is a button on the operator page", async () => {
    const { user } = openPage("/operator", { health: makeHealth() });
    await heading("The operator page");
    const page = within(screen.getByRole("main"));
    await user.click(page.getByRole("link", { name: "Health of the site" }));
    expect(await heading("Everything works")).toHaveFocus();
  });

  it("shows every service level", async () => {
    openPage(HEALTH, { health: makeHealth() });
    await heading("Everything works");
    const webhooks = screen.getByText("99.9% of the valid webhooks get a 200", { selector: "h3" });
    const entry = within(webhooks.closest("li") as HTMLElement);
    expect(entry.getByText(/^99\.96% of 5,230, and 61% of the error budget/)).toBeVisible();
    expect(entry.getByRole("img")).toHaveAccessibleName(/^The goal was missed on \d+ \w+$/);
    expect(screen.getByText("Nothing was measured.")).toBeVisible();
    expect(screen.getAllByRole("img")).toHaveLength(2);
  });

  it("says which warnings are on and what to do", async () => {
    openPage(HEALTH, { health: TROUBLED, isOperator: true });
    expect(await heading("1 warning is on")).toBeVisible();
    expect(screen.getByRole("heading", { name: "canary" })).toBeVisible();
    expect(screen.getByText("On since 24 December at 03:15")).toBeVisible();
    expect(screen.getByText("Without data since 24 December at 04:00")).toBeVisible();
    expect(screen.queryByRole("heading", { name: "failures" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Runbook for canary" })).toHaveAttribute(
      "href",
      expect.stringMatching(/runbook\.md#canary$/),
    );
  });

  it("has no list of warnings when none is on", async () => {
    openPage(HEALTH, { health: makeHealth() });
    await heading("Everything works");
    expect(screen.queryByRole("heading", { name: "Warnings" })).not.toBeInTheDocument();
  });

  it("shows an operator every account that was different", async () => {
    const { user } = openPage(HEALTH, { health: TROUBLED, isOperator: true });
    await heading("1 warning is on");
    expect(screen.getByText("Different in access.plan and subscription.seats")).toBeVisible();
    expect(screen.getByText("Couldn't be compared")).toBeVisible();
    await user.click(await link("cus-1"));
    expect(await heading("On the Free plan")).toHaveFocus();
  });

  it("works without an account, but doesn't name the ones that were different", async () => {
    openPage(HEALTH, { health: TROUBLED, signedIn: false });
    expect(await heading("1 warning is on")).toBeVisible();
    expect(screen.getByRole("heading", { name: "Nightly comparison with Stripe" })).toBeVisible();
    expect(screen.queryByText("Couldn't be compared")).not.toBeInTheDocument();
  });

  it("still opens when the login can't be checked", async () => {
    const { api } = openPage(HEALTH, { health: makeHealth(), isOperator: true });
    api.refuse("POST /v1/session/operator/refresh", "server-error", 500);
    expect(await heading("Everything works")).toBeVisible();
  });

  it("has nothing to show before the first check", async () => {
    openPage(HEALTH);
    expect(await heading("Nothing is measured yet")).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Service levels" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Warnings" })).not.toBeInTheDocument();
    expect(screen.getByText("There hasn't been one yet.")).toBeVisible();
  });

  it("can be loaded again after a problem", async () => {
    const { api, user } = openPage(HEALTH, { health: makeHealth() });
    api.refuse("GET /v1/health", "server-error", 500);
    expect(await heading("The health of the site couldn't be loaded")).toBeVisible();
    api.forget();
    await user.click(await button("Try again"));
    expect(await heading("Everything works")).toBeVisible();
  });
});
