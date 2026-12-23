import { screen, waitFor, within } from "@testing-library/dom";
import { describe, expect, it } from "vitest";
import { button, link } from "@/testing/find";
import { forPerson, makeRequest, onPro, TRIAL_ENDS, wantsRefund } from "@/testing/fixtures";
import { openPage } from "@/testing/open-page";

const OWN = "POST /v1/demo/refunds/in_2/decision";
const DECIDE = "POST /v1/admin/customers/cus-1/refunds/in_2/decision";
const ANSWER = "POST /v1/admin/customers/cus-1/questions/question-1/answer";

const refund = wantsRefund();

const requestList = () => screen.findByRole("heading", { level: 2, name: "Requests" });

const sentTo = (api: ReturnType<typeof openPage>["api"], wanted: string) =>
  api.sent.filter(({ request }) => request === wanted);

describe("requests on the operator page", () => {
  it("let visitors approve a refund of their own account", async () => {
    const { api, user } = openPage("/operator", { me: onPro(), requests: [makeRequest(refund)] });
    const decided = { ...refund.refund, state: "approved", decided_at: TRIAL_ENDS };
    api.give(OWN, decided, { requests: [] });
    expect(
      await screen.findByRole("heading", { name: "Refund of $10.00 for invoice EVG-0002" }),
    ).toBeVisible();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    await user.click(await button("Give $10.00 back"));
    expect(
      await screen.findByText(
        "You approved the refund. Stripe sends the $10.00 back in a few seconds.",
      ),
    ).toBeVisible();
    expect(await screen.findByText("None of yours is waiting right now.")).toBeVisible();
    expect(await requestList()).toHaveFocus();
    expect(sentTo(api, OWN)).toEqual([{ request: OWN, body: { approved: true } }]);
  });

  it("let an operator reject a refund with a note", async () => {
    const { api, user } = openPage("/operator", {
      isOperator: true,
      requests: [makeRequest(refund)],
    });
    api.give(DECIDE, { ...refund.refund, state: "rejected" }, { requests: [] });
    const note = await screen.findByRole("textbox", { name: "Note for the customer, if you like" });
    await user.type(note, " You used it all month. ");
    const answer = api.hold(DECIDE);
    await user.click(await button("Reject"));
    expect(await button("Rejecting…")).toHaveAttribute("aria-disabled", "true");
    expect(await button("Give $10.00 back")).toHaveAttribute("aria-disabled", "true");
    answer();
    expect(
      await screen.findByText("You rejected the refund, so the $10.00 stay paid."),
    ).toBeVisible();
    expect(await screen.findByText("Nobody is waiting right now.")).toBeVisible();
    expect(sentTo(api, DECIDE)).toEqual([
      { request: DECIDE, body: { approved: false, note: "You used it all month." } },
    ]);
  });

  it("send no note when there is none", async () => {
    const { api, user } = openPage("/operator", {
      isOperator: true,
      requests: [makeRequest(refund)],
    });
    api.give(DECIDE, { ...refund.refund, state: "approved" }, { requests: [] });
    await user.click(await button("Give $10.00 back"));
    await waitFor(() =>
      expect(sentTo(api, DECIDE)).toEqual([
        { request: DECIDE, body: { approved: true, note: null } },
      ]),
    );
  });

  it("say when somebody else was faster", async () => {
    const { api, user } = openPage("/operator", { me: onPro(), requests: [makeRequest(refund)] });
    api.refuse(OWN, "refund-decided", 409);
    await user.click(await button("Give $10.00 back"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Somebody else has already decided about this refund.",
    );
  });

  it("show what the assistant knew and lead to the customer", async () => {
    const { user } = openPage("/operator", { me: onPro(), requests: [makeRequest(refund)] });
    const facts = await screen.findByText(/The last payment was \$10\.00 on 29 December 2026/);
    expect(facts).not.toBeVisible();
    await user.click(screen.getByText("What the assistant knew about the account"));
    expect(facts).toBeVisible();
    const request = within(facts.closest("article") as HTMLElement);
    expect(request.getByRole("link", { name: "cus-1" })).toHaveAttribute(
      "href",
      "/operator/customers/cus-1",
    );
    expect(request.getByText("5 minutes ago")).toBeVisible();
  });

  it("let an operator answer a question", async () => {
    const { api, user } = openPage("/operator", {
      isOperator: true,
      requests: [makeRequest(forPerson())],
    });
    api.give(ANSWER, forPerson(), { requests: [] });
    const send = await button("Send the answer");
    await user.type(screen.getByRole("textbox", { name: "Your answer" }), " Yes, it's sent. ");
    await user.click(send);
    expect(await screen.findByText("The customer can see your answer now.")).toBeVisible();
    expect(await requestList()).toHaveFocus();
    expect(sentTo(api, ANSWER)).toEqual([{ request: ANSWER, body: { text: "Yes, it's sent." } }]);
  });

  it("say when the assistant had no answer", async () => {
    const answered = makeRequest(forPerson({ answer: "It costs $10.00." }));
    const failed = makeRequest(forPerson({ id: "question-2", state: "failed", answer: null }));
    openPage("/operator", { isOperator: true, requests: [answered, failed] });
    expect(await screen.findByText("The assistant couldn't answer this.")).toBeVisible();
    expect(screen.getAllByText("The assistant answered:")).toHaveLength(1);
  });

  it("don't let visitors answer a question", async () => {
    openPage("/operator", { me: onPro(), requests: [makeRequest(forPerson(), { facts: null })] });
    expect(await screen.findByText(/^Only an operator can answer it/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Send the answer" })).not.toBeInTheDocument();
    expect(screen.queryByText("What the assistant knew about the account")).not.toBeInTheDocument();
  });

  it("come in pages", async () => {
    const requests = Array.from({ length: 24 }, (_, index) =>
      makeRequest(wantsRefund({}, `question-${index}`)),
    );
    const { user } = openPage("/operator", { isOperator: true, requests });
    await user.click(await button("Show more"));
    expect(await button("That's all")).toBeVisible();
    expect(screen.getAllByRole("article")).toHaveLength(24);
  });

  it("can be loaded again after a problem", async () => {
    const { api, user } = openPage("/operator", { me: onPro() });
    api.refuse("GET /v1/admin/requests", "server-error", 500);
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong");
    api.forget();
    await user.click(await button("Try again"));
    expect(await screen.findByText("None of yours is waiting right now.")).toBeVisible();
    expect(await link("cus-1")).toBeVisible();
  });
});
