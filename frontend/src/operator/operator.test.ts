import { screen, waitFor, within } from "@testing-library/dom";
import { describe, expect, it } from "vitest";
import type { Queue } from "@/operator/queries";
import { button, heading, link } from "@/testing/find";
import {
  CLOCK_ID,
  isLate,
  makeFailedEvent,
  makeWorkflow,
  onPro,
  STRIPE_ID,
  summaryOf,
  TODAY,
} from "@/testing/fixtures";
import { openPage } from "@/testing/open-page";
import { lateEntries } from "@/testing/scenarios";

const WAITING: Queue = { waiting: 2, last_move: null };
const OTHER = summaryOf(onPro({ id: "other-customer", plan: "team" }), { stripe_id: "cus_other" });

const sentBack = (waiting = 0): Queue => ({
  waiting,
  last_move: { status: "completed", started_at: new Date().toISOString(), moved: 2 },
});

describe("the operator page", () => {
  it("can be loaded again after a problem", async () => {
    const { api, user } = openPage("/operator");
    api.refuse("GET /v1/admin/dead-letters", "server-error", 500);
    expect(await heading("The operator page couldn't be loaded")).toBeVisible();
    api.forget();
    await user.click(await button("Try again"));
    expect(await heading("The operator page")).toBeVisible();
  });

  it("shows visitors their own account and says so", async () => {
    const { user } = openPage("/account");
    await heading("You're on the Free plan");
    await user.click(await link("Operator page"));
    expect(await heading("The operator page")).toHaveFocus();
    expect(document.title).toBe("Operator page - Evergreen");
    expect(screen.getByText(/You only see your own demo account\.$/)).toBeVisible();
    expect(await screen.findByRole("row", { name: "cus-1 Free 2 hours ago" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Stuck events" })).not.toBeInTheDocument();
    expect(await button("Log in as an operator")).toBeVisible();
  });

  it("opens for visitors who start a demo there", async () => {
    const { user } = openPage("/operator", { signedIn: false });
    await user.click(await button("Start a new demo"));
    expect(await heading("The operator page")).toHaveFocus();
    expect(await link("cus-1")).toBeVisible();
  });

  it("has nothing to search for a visitor", async () => {
    const { api } = openPage("/operator?search=cus_nobody");
    expect(await link("cus-1")).toBeVisible();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(api.sent.map(({ request }) => request)).toContain("GET /v1/admin/customers");
  });

  it("finds a customer by an ID and shows everybody again", async () => {
    const { user } = openPage("/operator", { isOperator: true, others: [OTHER] });
    await screen.findByRole("link", { name: "other-cu" });
    const field = screen.getByRole("textbox", { name: "Whole ID of a customer or a test clock" });
    await user.type(field, ` ${STRIPE_ID} {Enter}`);
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(2));
    expect(screen.getByRole("link", { name: "cus-1" })).toBeVisible();
    await user.click(await button("Show all"));
    expect(await screen.findByRole("link", { name: "other-cu" })).toBeVisible();
  });

  it("says when an ID finds nobody", async () => {
    openPage("/operator?search=cus_nobody", { isOperator: true });
    expect(await screen.findByText("There's no customer with this ID.")).toBeVisible();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("says when there are no customers at all", async () => {
    const { api } = openPage("/operator", { isOperator: true });
    api.give("GET /v1/admin/customers", { items: [], next_cursor: null });
    expect(await screen.findByText("There are no customers right now.")).toBeVisible();
  });

  it("shows more customers and says when that's all", async () => {
    const others = Array.from({ length: 24 }, (_, index) =>
      summaryOf(onPro({ id: `${index}`.padStart(8, "0") })),
    );
    const { api, user } = openPage("/operator", { isOperator: true, others });
    const more = await button("Show more");
    expect(screen.getAllByRole("row")).toHaveLength(21);
    api.refuse("GET /v1/admin/customers", "server-error", 500);
    await user.click(more);
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong");
    api.forget();
    await user.click(more);
    expect(await button("That's all")).toHaveFocus();
    expect(screen.getAllByRole("row")).toHaveLength(26);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("stuck events", () => {
  const failed = [
    makeFailedEvent(),
    makeFailedEvent({ id: "evt_2", type: "invoice.paid", failed_with: "OldVersionError" }),
    makeFailedEvent({ id: "evt_3", customer_id: null }),
  ];

  it("can only be sent back by an operator", async () => {
    openPage("/operator", { failed: failed.slice(0, 1) });
    expect(await heading("1 event is stuck")).toBeVisible();
    expect(screen.getByRole("heading", { name: "Stuck events" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Send everything back" })).not.toBeInTheDocument();
  });

  it("are listed for each customer with the reason", async () => {
    openPage("/operator", { failed, isOperator: true, queue: { ...WAITING, waiting: 5 } });
    expect(await heading("5 events are stuck")).toBeVisible();
    const event = screen.getByRole("heading", { name: "invoice.paid" }).closest("li");
    const row = within(event as HTMLElement);
    expect(row.getByText(/^Other events of this customer/)).toBeVisible();
    expect(
      row.getByText("Try 3 failed on 22 December at 13:53 with OldVersionError"),
    ).toBeVisible();
    expect(screen.getByRole("heading", { name: "Unknown customer" })).toBeVisible();
    expect(screen.getByText(/could write down why 2 more failed/)).toBeVisible();
  });

  it("go back to the queue and leave the list when they work", async () => {
    const { api, look, user } = openPage("/operator", {
      failed,
      isOperator: true,
      queue: WAITING,
    });
    api.give("POST /v1/admin/dead-letters/redrive", { events: 2 }, { queue: sentBack() });
    const back = await button("Send everything back");
    await user.click(back);
    expect(await screen.findByText(/^Everything went back and is tried again/)).toBeVisible();
    expect(back).toHaveAttribute("aria-disabled", "true");
    await look({ failed: [] }, "failed-events");
    expect(await heading("Nothing is stuck")).toBeVisible();
  });

  it("say why they can't go back right now", async () => {
    const { api, user } = openPage("/operator", { failed, isOperator: true, queue: WAITING });
    api.refuse("POST /v1/admin/dead-letters/redrive", "redrive-running", 409);
    await user.click(await button("Send everything back"));
    expect(await screen.findByRole("alert")).toHaveTextContent("already on their way back");
  });
});

describe("the page of a customer", () => {
  it("opens from the list", async () => {
    const { user } = openPage("/operator", {
      me: isLate(),
      entries: lateEntries,
      workflows: [makeWorkflow(), makeWorkflow({ invoice_id: "in_0", status: "failed" })],
    });
    await user.click(await link("cus-1"));
    expect(await heading("The payment failed")).toHaveFocus();
    expect(document.title).toBe("Customer cus-1 - Evergreen");
    expect(screen.getByRole("region", { name: /^The customer's days\./ })).toBeVisible();
    expect(
      await screen.findByRole("heading", { name: "The payment of $10.00 failed" }),
    ).toBeVisible();
    expect(screen.queryByRole("link", { name: "Read the email" })).not.toBeInTheDocument();
    expect(screen.getByText("Sends the last email on Friday, 5 February")).toBeVisible();
    expect(screen.getByText("Stopped by an error")).toBeVisible();
    expect(screen.getByText(STRIPE_ID)).toBeVisible();
    expect(screen.getByText(CLOCK_ID)).toBeVisible();
    await user.click(await link("Back to the operator page"));
    expect(await heading("The operator page")).toHaveFocus();
  });

  it("says when nothing has happened yet", async () => {
    openPage("/operator/customers/cus-1");
    expect(await heading("On the Free plan")).toBeVisible();
    expect(
      await screen.findByText("Stripe hasn't sent anything about this customer."),
    ).toBeVisible();
    expect(screen.getByText(/^None is running\./)).toBeVisible();
  });

  it("shows not found for an unknown customer", async () => {
    const { user } = openPage("/operator/customers/somebody-else");
    expect(await heading("There's no customer with this ID")).toBeVisible();
    await user.click(await link("Back to the operator page"));
    expect(await heading("The operator page")).toBeVisible();
  });

  it("follows the customer's clock", async () => {
    openPage("/operator/customers/cus-1", { me: onPro({ moving_to: TODAY }) });
    expect(await heading("On Pro")).toBeVisible();
  });
});
