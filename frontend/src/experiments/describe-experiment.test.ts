import { describe, expect, it } from "vitest";
import { describeExperiment } from "@/experiments/describe-experiment";
import { makeExperiment } from "@/testing/fixtures";

const at = (seconds: number) => new Date(Date.UTC(2026, 11, 23, 9, 0, seconds)).toISOString();

describe("sending the last event again", () => {
  it.each([
    [4, "The last event is on its way again. 4 of 10 arrived."],
    [10, "The last event arrived 10 more times and nothing changed, which is how it should be."],
  ])("tells it after %i of 10", (handled, text) => {
    expect(describeExperiment(makeExperiment("resend", { handled }))).toBe(text);
  });
});

describe("sending every event again", () => {
  it.each([
    [{ handled: 9 }, "23 events in a random order. 9 of 23 arrived."],
    [
      { handled: 23 },
      "23 events arrived again in a random order and everything is still the same, which is how it should be.",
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
      "One event arrived again in a random order and everything is still the same, which is how it should be.",
    ],
  ])("tells it for %o", (changes, text) => {
    expect(describeExperiment(makeExperiment("shuffle", { sent: 23, ...changes }))).toBe(text);
  });
});

describe("a crash", () => {
  const stopped = "The server stopped in the middle of an event, before anything was saved.";

  it("waits for an event", () => {
    const waiting = makeExperiment("crash", { event_type: null, sent: 1 });
    expect(describeExperiment(waiting)).toBe(
      "An event from Stripe is on its way. The server stops when it arrives.",
    );
  });

  it.each([
    [null, `${stopped} It tries again after 10 seconds.`],
    [0, `${stopped} The next try finished it one second later, so nothing got lost.`],
    [11, `${stopped} The next try finished it 11 seconds later, so nothing got lost.`],
    [190, `${stopped} The next try finished it 3 minutes later, so nothing got lost.`],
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
