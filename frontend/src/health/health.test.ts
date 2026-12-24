import { screen, within } from "@testing-library/dom";
import { describe, expect, it } from "vitest";
import { button, heading, link } from "@/testing/find";
import { makeHealth, makeObjective, TROUBLED } from "@/testing/health";
import { openPage } from "@/testing/open-page";

const HEALTH = "/operator/health";

describe("the health page", () => {
  it("is one step away from the operator page", async () => {
    const { user } = openPage("/operator", { health: makeHealth() });
    await user.click(await link("Health of the site"));
    expect(await heading("Everything works")).toHaveFocus();
    expect(document.title).toBe("Health of the site - Evergreen");
    await user.click(await link("Back to the operator page"));
    expect(await heading("The operator page")).toHaveFocus();
  });

  it("shows how well every promise is kept", async () => {
    openPage(HEALTH, { health: makeHealth() });
    await heading("Everything works");
    const webhooks = screen.getByText("99.9% of the valid webhooks get a 200", { selector: "h3" });
    const entry = within(webhooks.closest("li") as HTMLElement);
    expect(entry.getByText(/it was 99\.96% of 5,230, and 61% of the error budget/)).toBeVisible();
    expect(entry.getByRole("img")).toHaveAccessibleName(/2 kept the promise, 1 didn't and 27 had/);
    expect(entry.getByText(/^The promise wasn't kept on \d+ \w+\.$/)).toBeVisible();
    expect(screen.getByText("Nothing was measured in the last 30 days.")).toBeVisible();
    expect(screen.getAllByRole("img")).toHaveLength(2);
  });

  it("has the numbers of every day", async () => {
    const { user } = openPage(HEALTH, { health: makeHealth({ objectives: [makeObjective()] }) });
    await heading("Everything works");
    expect(screen.getByRole("table")).not.toBeVisible();
    await user.click(screen.getByText("Every day in numbers"));
    expect(screen.getByRole("table")).toBeVisible();
    const rows = screen.getAllByRole("row").map(({ textContent }) => textContent);
    expect(rows).toHaveLength(4);
    expect(rows.at(-1)).toMatch(/1,229\s*1,230$/);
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
      expect.stringMatching(/runbooks\/canary\.md$/),
    );
    expect(screen.getByText("The other one is quiet.")).toBeVisible();
  });

  it("shows an operator every account that was different", async () => {
    const { user } = openPage(HEALTH, { health: TROUBLED, isOperator: true });
    await heading("1 warning is on");
    expect(screen.getByText("Different in access.plan and subscription.seats")).toBeVisible();
    expect(screen.getByText("Couldn't be compared")).toBeVisible();
    expect(screen.queryByText(/^Visitors only see/)).not.toBeInTheDocument();
    await user.click(await link("cus-1"));
    expect(await heading("On the Free plan")).toHaveFocus();
  });

  it("tells visitors that the list has more accounts than theirs", async () => {
    const accounts = TROUBLED.comparison?.accounts.slice(0, 1) ?? [];
    const comparison = TROUBLED.comparison && { ...TROUBLED.comparison, accounts };
    openPage(HEALTH, { health: { ...TROUBLED, comparison } });
    expect(await link("cus-1")).toBeVisible();
    expect(screen.getByText(/^Visitors only see their own account/)).toBeVisible();
  });

  it("has nothing to show before the first check", async () => {
    openPage(HEALTH);
    expect(await heading("Nothing is measured yet")).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Promises" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Warnings" })).not.toBeInTheDocument();
    expect(screen.getByText(/No night has been compared yet\.$/)).toBeVisible();
  });

  it("can be loaded again after a problem", async () => {
    const { api, user } = openPage(HEALTH, { health: makeHealth() });
    api.refuse("GET /v1/admin/health", "server-error", 500);
    expect(await heading("The health of the site couldn't be loaded")).toBeVisible();
    api.forget();
    await user.click(await button("Try again"));
    expect(await heading("Everything works")).toBeVisible();
  });
});
