import { describe, expect, it } from "vitest";
import { describeExperiment } from "@/experiments/describe-experiment";
import { makeExperiment } from "@/testing/fixtures";

const at = (seconds: number) => new Date(Date.UTC(2026, 11, 23, 9, 0, seconds)).toISOString();

describe("sending the last event again", () => {
  it.each([
    [4, "Stripe's last event, invoice.paid, is on its way again. 4 of 10 arrived."],
    [10, "invoice.paid arrived 10 more times, and nothing changed."],
  ])("tells it after %i of 10", (handled, text) => {
    expect(describeExperiment(makeExperiment("resend", { handled }))).toBe(text);
  });
});

describe("sending every event again", () => {
  it.each([
    [{ handled: 9 }, "23 events in a random order. 9 of 23 arrived."],
    [
      { handled: 23 },
      "23 events arrived again in a random order, and everything is still the same.",
    ],
    [
      { handled: 23, changed: 1 },
      "23 events arrived again in a random order. One of them changed something, because Stripe had news in the meantime.",
    ],
    [
      { handled: 23, changed: 2 },
      "23 events arrived again in a random order. 2 of them changed something, because Stripe had news in the meantime.",
    ],
    [
      { sent: 1, handled: 1 },
      "One event arrived again in a random order, and everything is still the same.",
    ],
  ])("tells it for %o", (changes, text) => {
    expect(describeExperiment(makeExperiment("shuffle", { sent: 23, ...changes }))).toBe(text);
  });
});

describe("a crash", () => {
  const stopped =
    "The server stopped in the middle of customer.updated, before anything was saved.";

  it("waits for an event", () => {
    const waiting = makeExperiment("crash", { event_type: null, sent: 1 });
    expect(describeExperiment(waiting)).toBe("Waiting for the next event from Stripe.");
  });

  it.each([
    [null, `${stopped} It tries again after 10 seconds.`],
    [0, `${stopped} The next try finished it one second later.`],
    [11, `${stopped} The next try finished it 11 seconds later.`],
    [190, `${stopped} The next try finished it 3 minutes later.`],
  ])("tells when the event was finished, %s seconds later", (seconds, text) => {
    const crashed = makeExperiment("crash", {
      crashed_at: at(0),
      event_type: "customer.updated",
      handled_at: seconds === null ? null : at(seconds),
      sent: 1,
    });
    expect(describeExperiment(crashed)).toBe(text);
  });
});
