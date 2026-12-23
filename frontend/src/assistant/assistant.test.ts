import { screen, waitFor, within } from "@testing-library/dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Question } from "@/assistant/queries";
import { button, heading, link } from "@/testing/find";
import { isLate, makeQuestion, onPro, TRIAL_ENDS, wantsRefund } from "@/testing/fixtures";
import { openPage } from "@/testing/open-page";
import { PREVIEW, paidInvoices, refundEntry, refundedInvoices } from "@/testing/story";

const ASK = "POST /v1/assistant/questions";
const PRICE = "POST /v1/subscription/preview";
const EXAMPLE = "What happens if I cancel today?";
const TEAM = { plan: "team", seats: 10 } as const;

const waiting = (text: string) => makeQuestion({ text, state: "waiting", answer: null });

const wantsTeam = (changes: Partial<Question> = {}) =>
  makeQuestion({
    text: "What would Team cost for 10 people?",
    answer: "Team with 10 seats costs $60.00 a month.",
    suggestion: TEAM,
    ...changes,
  });

const field = () => screen.findByRole("textbox", { name: "Your question" });

const askedFor = (api: ReturnType<typeof openPage>["api"], wanted: string) =>
  api.sent.filter(({ request }) => request === wanted);

afterEach(() => {
  vi.useRealTimers();
});

describe("asking the assistant", () => {
  it("sends the question and shows the answer with a link to the invoice", async () => {
    const { api, look, user } = openPage("/account", { me: onPro(), invoices: paidInvoices });
    const question = waiting("What did I pay?");
    api.give(ASK, question, { questions: [question] });
    await user.type(await field(), "  What did I pay? {Enter}");
    expect(await screen.findByText("Looking at your account")).toBeVisible();
    expect(askedFor(api, ASK)).toEqual([{ request: ASK, body: { text: "What did I pay?" } }]);
    expect(await field()).toHaveValue("");
    expect(await button("Ask")).toHaveAttribute("aria-disabled", "true");

    const answer = "You paid $10.00 with invoice EVG-0002.";
    await look({ questions: [makeQuestion({ text: question.text, answer })] }, "questions");
    expect(await link("EVG-0002")).toHaveAttribute("href", "https://invoice.stripe.com/i/test");
    expect(await button("Ask")).not.toHaveAttribute("aria-disabled");
  });

  it("looks for the answer every second", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { api } = openPage("/account", { me: onPro(), questions: [waiting("What did I pay?")] });
    expect(await screen.findByText("Looking at your account")).toBeVisible();
    api.questions = [makeQuestion({ answer: "You paid $10.00." })];
    vi.advanceTimersByTime(1_000);
    expect(await screen.findByText("You paid $10.00.")).toBeVisible();
    const before = askedFor(api, "GET /v1/assistant/questions").length;
    vi.advanceTimersByTime(20_000);
    await Promise.resolve();
    expect(askedFor(api, "GET /v1/assistant/questions")).toHaveLength(before);
  });

  it("makes a new line with Shift and Enter, and sends nothing that is empty", async () => {
    const { api, user } = openPage("/account", { me: onPro() });
    const text = await field();
    await user.type(text, "{Enter}");
    await user.type(text, "One{Shift>}{Enter}{/Shift}two");
    expect(text).toHaveValue("One\ntwo");
    expect(askedFor(api, ASK)).toEqual([]);
  });

  it("asks an example with one press, and only once", async () => {
    const { api, user } = openPage("/account", { me: onPro(), invoices: paidInvoices });
    api.give(ASK, waiting(EXAMPLE), { questions: [makeQuestion({ text: EXAMPLE })] });
    const example = await button(EXAMPLE);
    await user.click(example);
    expect(await screen.findByRole("heading", { name: EXAMPLE })).toBeVisible();
    expect(example).toHaveAttribute("aria-disabled", "true");
    expect(example).toHaveFocus();
    await user.click(example);
    expect(askedFor(api, ASK)).toEqual([{ request: ASK, body: { text: EXAMPLE } }]);
  });

  it("keeps the text when the question couldn't be sent", async () => {
    const { api, user } = openPage("/account", { me: onPro() });
    api.refuse(ASK, "question-waiting", 409);
    await user.type(await field(), "What did I pay?{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The assistant is still working on your last question.",
    );
    expect(await field()).toHaveValue("What did I pay?");
  });

  it.each([
    [17, "This demo account can ask 3 more questions."],
    [19, "This demo account can ask 1 more question."],
    [20, "This demo account has used all of its 20 questions."],
  ])("counts down after %i questions", async (count, text) => {
    const questions = Array.from({ length: count }, (_, index) =>
      makeQuestion({ id: `question-${index}`, text: `Question ${index}` }),
    );
    openPage("/account", { me: onPro(), questions });
    expect(await screen.findByText(text)).toBeVisible();
    expect(screen.getByText(`${count - 1} earlier questions`)).toBeVisible();
    expect(screen.queryAllByRole("textbox")).toHaveLength(count < 20 ? 1 : 0);
  });

  it("keeps a question open that a person has to do with", async () => {
    const person = { sent_at: TRIAL_ENDS, answer: "Not yet.", answered_at: TRIAL_ENDS };
    const questions = [
      makeQuestion({ id: "question-4", text: "The newest one" }),
      makeQuestion({ id: "question-3", text: "For a person", person }),
      wantsRefund({ state: "rejected", decided_at: TRIAL_ENDS }),
      makeQuestion({ text: "An old one" }),
    ];
    const { api, user } = openPage("/account", { me: onPro(), questions });
    expect(await screen.findByText("Not yet.")).toBeVisible();
    expect(screen.getByText(/^A person rejected it on/)).toBeVisible();
    expect(screen.getByRole("heading", { name: "An old one" })).not.toBeVisible();

    const next = waiting("One more");
    api.give(ASK, next, { questions: [{ ...next, id: "question-5" }, ...questions] });
    const sent = screen.getByRole("heading", { name: "For a person" });
    await user.type(await field(), "One more{Enter}");
    expect(await screen.findByRole("heading", { name: "One more" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "For a person" })).toBe(sent);
    expect(screen.getByText("2 earlier questions")).toBeVisible();
  });

  it("says when the questions can't be loaded, and loads them again", async () => {
    const { api, user } = openPage("/account", { me: onPro() });
    api.refuse("GET /v1/assistant/questions", "server-error", 500);
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong");
    api.forget();
    await user.click(await button("Try again"));
    expect(await field()).toBeVisible();
  });
});

describe("an answer about another plan", () => {
  it("shows the exact price and changes the plan", async () => {
    const { api, look, user } = openPage("/account", { me: onPro(), questions: [wantsTeam()] });
    api.give(PRICE, PREVIEW);
    api.give("POST /v1/subscription/change", { ...TEAM, status: "done", payment_url: null });
    expect(await screen.findByRole("heading", { name: "You pay $53.23 today" })).not.toHaveFocus();
    expect(screen.queryByRole("button", { name: /again$/ })).not.toBeInTheDocument();
    expect(askedFor(api, PRICE)).toEqual([{ request: PRICE, body: TEAM }]);
    await user.click(await button("Pay $53.23 and change"));
    expect(await screen.findByText(/^Stripe is confirming Team with 10 seats\./)).toBeVisible();
    expect(await button("Waiting for Stripe…")).toHaveAttribute("aria-disabled", "true");
    await look({ me: onPro({ ...TEAM, version: 9 }) });
    expect(await screen.findByText("That's your plan now: Team with 10 seats.")).toBeVisible();
    expect(screen.queryByRole("heading", { name: /^You pay/ })).not.toBeInTheDocument();
  });

  it("only asks for the price of an earlier question when somebody wants to know", async () => {
    const { api, user } = openPage("/account", {
      me: onPro(),
      questions: [makeQuestion(), wantsTeam({ id: "question-0" })],
    });
    api.give(PRICE, PREVIEW);
    await user.click(await screen.findByText("One earlier question"));
    const price = await button("See what you'd pay today");
    expect(askedFor(api, PRICE)).toEqual([]);
    await user.click(price);
    expect(await screen.findByRole("heading", { name: "You pay $53.23 today" })).toHaveFocus();
  });

  it("checks a price again that is out of date", async () => {
    const { api, user } = openPage("/account", { me: onPro(), questions: [wantsTeam()] });
    api.give(PRICE, PREVIEW);
    api.refuse("POST /v1/subscription/change", "preview-outdated", 409);
    await user.click(await button("Pay $53.23 and change"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Something changed since this price was made",
    );
    api.give(PRICE, { ...PREVIEW, due_today: 5000 });
    await user.click(await button("Check the price again"));
    expect(await screen.findByRole("heading", { name: "You pay $50.00 today" })).toHaveFocus();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("offers no change while a payment is late", async () => {
    const { api } = openPage("/account", { me: isLate(), questions: [wantsTeam()] });
    expect(await screen.findByText("Team with 10 seats costs $60.00 a month.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /pay today$/ })).not.toBeInTheDocument();
    expect(askedFor(api, PRICE)).toEqual([]);
  });

  it("can check the price again when Stripe didn't answer", async () => {
    const { api, user } = openPage("/account", { me: onPro(), questions: [wantsTeam()] });
    api.refuse(PRICE, "no-subscription", 409);
    expect(await screen.findByRole("alert")).toHaveTextContent("There's no plan to change yet");
    api.give(PRICE, PREVIEW);
    await user.click(await button("See what you'd pay today"));
    expect(await screen.findByRole("heading", { name: "You pay $53.23 today" })).toBeVisible();
  });
});

describe("an answer about a refund", () => {
  it("leads to the operator page, where a person decides", async () => {
    const { user } = openPage("/account", { me: onPro(), questions: [wantsRefund()] });
    expect(
      await screen.findByRole("heading", { name: "Refund of $10.00 for invoice EVG-0002" }),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: "Ask a person" })).not.toBeInTheDocument();
    await user.click(await link("Decide on the operator page"));
    expect(await heading("The operator page")).toHaveFocus();
  });

  it("shows the decision, the note and the money that came back", async () => {
    const decided = { decided_at: TRIAL_ENDS, note: "Sorry about that." };
    const { look } = openPage("/account", {
      me: onPro(),
      invoices: paidInvoices,
      questions: [wantsRefund({ ...decided, state: "approved" })],
    });
    expect(await screen.findByText(/Stripe is sending the money back\.$/)).toBeVisible();
    expect(screen.getByText("They wrote: “Sorry about that.”")).toBeVisible();
    expect(
      screen.queryByRole("link", { name: "Decide on the operator page" }),
    ).not.toBeInTheDocument();
    await look({
      me: onPro({ version: 9 }),
      entries: [refundEntry],
      invoices: refundedInvoices,
      questions: [wantsRefund({ ...decided, state: "refunded" })],
    });
    expect(await screen.findByText(/, and the money went back to your card\.$/)).toBeVisible();
    expect(await screen.findByRole("cell", { name: "Refunded" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "$10.00 went back to the card" })).toBeVisible();
  });
});

describe("asking a person", () => {
  it("sends the question on and shows the answer", async () => {
    const { api, look, user } = openPage("/account", {
      me: onPro(),
      questions: [makeQuestion({ state: "failed", answer: null })],
    });
    const request = "POST /v1/assistant/questions/question-1/person";
    const person = { sent_at: TRIAL_ENDS, answer: null, answered_at: null };
    const sent = makeQuestion({ state: "failed", answer: null, person });
    api.give(request, sent, { questions: [sent] });
    const ask = await button("Ask a person");
    await user.click(ask);
    expect(await screen.findByText(/^It's on the operator page now/)).toBeVisible();
    expect(await button("Sent to a person")).toHaveAttribute("aria-disabled", "true");
    expect(ask).toHaveFocus();

    const answered = { ...person, answer: "It was a mistake.", answered_at: TRIAL_ENDS };
    await look({ questions: [{ ...sent, person: answered }] }, "questions");
    const title = await screen.findByRole("heading", { name: "A person answered" });
    expect(within(title.parentElement as HTMLElement).getByText("It was a mistake.")).toBeVisible();
  });

  it("says when it couldn't be sent", async () => {
    const { api, user } = openPage("/account", { me: onPro(), questions: [makeQuestion()] });
    api.refuse("POST /v1/assistant/questions/question-1/person", "server-error", 500);
    await user.click(await button("Ask a person"));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("went wrong"));
    expect(await button("Ask a person")).not.toHaveAttribute("aria-disabled");
  });
});
