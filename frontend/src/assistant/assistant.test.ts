import { screen } from "@testing-library/dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { button, link } from "@/testing/find";
import { makeQuestion, onPro } from "@/testing/fixtures";
import { openPage } from "@/testing/open-page";
import { paidInvoices } from "@/testing/story";

const ASK = "POST /v1/assistant/questions";
const EXAMPLE = "What happens if I cancel today?";

const waiting = (text: string) => makeQuestion({ text, state: "waiting", answer: null });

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

  it("says when the questions can't be loaded, and loads them again", async () => {
    const { api, user } = openPage("/account", { me: onPro() });
    api.refuse("GET /v1/assistant/questions", "server-error", 500);
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong");
    api.forget();
    await user.click(await button("Try again"));
    expect(await field()).toBeVisible();
  });
});
