import { fireEvent, screen, waitFor } from "@testing-library/dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { operatorVisit } from "@/api/visit";
import { goTo } from "@/lib/leave";
import { LOGIN_PAGE, LOGOUT_PAGE } from "@/testing/fake-api";
import { button, heading, link } from "@/testing/find";
import { onPro, summaryOf } from "@/testing/fixtures";
import { openPage } from "@/testing/open-page";

vi.mock(import("@/lib/leave"), async (load) => ({ ...(await load()), goTo: vi.fn() }));

const OTHER = summaryOf(onPro({ id: "other-customer" }));
const CAME_BACK = "/operator?code=code-1&state=state-1";
const LOG_IN = "Log in as an operator";

beforeEach(() => {
  vi.mocked(goTo).mockClear();
});

describe("the login of an operator", () => {
  it.each([
    ["without a demo account", "/operator", false],
    ["on the page of a customer", "/operator/customers/cus-1", false],
    ["at the end of the operator page", "/operator", true],
  ])("starts %s", async (_, address, signedIn) => {
    const { user } = openPage(address, { signedIn });
    await user.click(await button(LOG_IN));
    await waitFor(() => expect(goTo).toHaveBeenCalledWith(LOGIN_PAGE));
    expect(await button("Opening the login page…")).toHaveAttribute("aria-disabled", "true");
    fireEvent(window, new PageTransitionEvent("pageshow", { persisted: true }));
    expect(await button(LOG_IN)).not.toHaveAttribute("aria-disabled", "true");
  });

  it("says when it can't start", async () => {
    const { api, user } = openPage("/operator");
    api.refuse("POST /v1/session/operator/start", "too-many-requests", 429);
    await user.click(await button(LOG_IN));
    expect(await screen.findByRole("alert", {}, { timeout: 5_000 })).toHaveTextContent(
      "That was a lot at once.",
    );
    expect(goTo).not.toHaveBeenCalled();
  });

  it("shows everything after coming back", async () => {
    const { api } = openPage(CAME_BACK, { others: [OTHER], signedIn: false });
    expect(await heading("Nothing is stuck")).toHaveFocus();
    expect(await link("other-cu")).toBeVisible();
    expect(await button("Log out")).toBeVisible();
    expect(screen.queryByRole("button", { name: LOG_IN })).not.toBeInTheDocument();
    expect(api.sent.filter(({ request }) => request.includes("/session"))).toEqual([
      {
        request: "POST /v1/session/operator",
        body: { code: "code-1", state: "state-1" },
      },
    ]);
  });

  it("goes back to where it started", async () => {
    sessionStorage.setItem("login-from", "/operator/customers/cus-1");
    openPage(CAME_BACK, { me: onPro(), signedIn: false });
    expect(await heading("On Pro")).toHaveFocus();
  });

  it.each([
    ["login-failed", 401, /^It took too long, or it came back to another browser\./],
    ["not-allowed", 403, "This login doesn't have operator rights."],
  ])("can be tried again after %s, from the same place", async (code, status, text) => {
    sessionStorage.setItem("login-from", "/operator/customers/cus-1");
    const { api, user } = openPage(CAME_BACK, { signedIn: false });
    api.refuse("POST /v1/session/operator", code, status);
    expect(await heading("The login didn't work")).toBeVisible();
    expect(screen.getByText(text)).toBeVisible();
    await user.click(await button("Try again"));
    await waitFor(() => expect(goTo).toHaveBeenCalledWith(LOGIN_PAGE));
    expect(sessionStorage.getItem("login-from")).toBe("/operator/customers/cus-1");
  });

  it("says when the login page refused, and lets a visitor go on", async () => {
    const { api, user } = openPage("/operator?error=access_denied&state=state-1");
    expect(await heading("The login didn't work")).toBeVisible();
    expect(api.sent).toEqual([]);
    await user.click(await link("Go on without a login"));
    expect(await heading("The operator page")).toHaveFocus();
    expect(await button(LOG_IN)).toBeVisible();
  });

  it("isn't asked for when nobody logged in here", async () => {
    const { api } = openPage("/operator");
    expect(await heading("The operator page")).toBeVisible();
    const sessions = api.sent.filter(({ request }) => request.includes("/session"));
    expect(sessions).toMatchObject([{ request: "POST /v1/session/refresh" }]);
  });
});

describe("logging out", () => {
  it("only leaves the visitor's own demo account", async () => {
    const { user } = openPage("/operator", { isOperator: true, others: [OTHER] });
    expect(await link("other-cu")).toBeVisible();
    await user.click(await button("Log out"));
    expect(await screen.findByText(/You only see your own demo account\.$/)).toBeVisible();
    expect(await heading("The operator page")).toHaveFocus();
    expect(await link("cus-1")).toBeVisible();
    expect(screen.queryByRole("link", { name: "other-cu" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Log out" })).not.toBeInTheDocument();
    expect(goTo).toHaveBeenCalledWith(LOGOUT_PAGE);
  });

  it("counts in every tab", async () => {
    openPage("/operator", { isOperator: true, others: [OTHER] });
    expect(await link("other-cu")).toBeVisible();
    operatorVisit.forget();
    fireEvent(window, new StorageEvent("storage"));
    expect(await screen.findByText(/You only see your own demo account\.$/)).toBeVisible();
    expect(screen.queryByRole("link", { name: "other-cu" })).not.toBeInTheDocument();
  });

  it("doesn't leave the others on the page until the next answer", async () => {
    const { api, user } = openPage("/operator", { isOperator: true, others: [OTHER] });
    expect(await link("other-cu")).toBeVisible();
    api.refuse("GET /v1/admin/customers", "server-error", 500);
    await user.click(await button("Log out"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong");
    expect(screen.queryByRole("link", { name: "other-cu" })).not.toBeInTheDocument();
  });

  it("leaves nothing without a demo account", async () => {
    const { user } = openPage("/operator/customers/cus-1", { isOperator: true, signedIn: false });
    await heading("On the Free plan");
    await user.click(await button("Log out"));
    expect(await heading("There's no demo account here")).toHaveFocus();
  });

  it("says when it didn't work", async () => {
    const { api, user } = openPage("/operator", { isOperator: true });
    api.refuse("DELETE /v1/session/operator", "server-error", 500);
    await user.click(await button("Log out"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong");
    expect(await button("Log out")).toBeEnabled();
    expect(goTo).not.toHaveBeenCalled();
  });

  it("happens by itself when the login is over", async () => {
    const { look } = openPage("/operator", { isOperator: true, others: [OTHER] });
    expect(await link("other-cu")).toBeVisible();
    await look({ isOperator: false }, "failed-events");
    expect(await screen.findByText(/You only see your own demo account\.$/)).toBeVisible();
    expect(await link("cus-1")).toBeVisible();
    expect(screen.queryByRole("link", { name: "other-cu" })).not.toBeInTheDocument();
  });

  it("happens by itself when the login ends during a click", async () => {
    const queue = { waiting: 1, last_move: null };
    const { api, user } = openPage("/operator", { isOperator: true, others: [OTHER], queue });
    expect(await link("other-cu")).toBeVisible();
    api.isOperator = false;
    await user.click(await button("Send everything back"));
    expect(await screen.findByText(/You only see your own demo account\.$/)).toBeVisible();
    expect(screen.queryByRole("link", { name: "other-cu" })).not.toBeInTheDocument();
  });

  it("isn't offered on the page of the demo account", async () => {
    const { user } = openPage("/operator", { isOperator: true });
    expect(await button("Log out")).toBeVisible();
    expect(screen.queryByText(/^Demo ends in/)).not.toBeInTheDocument();
    await user.click(await link("Your account"));
    expect(await screen.findByText(/^Demo ends in/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Log out" })).not.toBeInTheDocument();
  });
});
