import { describe, expect, it } from "vitest";
import {
  describeQueue,
  describeStuck,
  groupByCustomer,
  reasonOf,
} from "@/operator/describe-events";
import type { Queue } from "@/operator/queries";
import { makeFailedEvent } from "@/testing/fixtures";

const NOW = Date.parse("2026-12-22T15:00:00Z");
const EMPTY: Queue = { waiting: 0, last_move: null };
const event = makeFailedEvent();

const moved = (status: "completed" | "running", minutes: number): Queue => ({
  waiting: 0,
  last_move: { status, started_at: new Date(NOW - minutes * 60_000).toISOString(), moved: 1 },
});

describe("the sentence about stuck events", () => {
  it("says that all is well", () => {
    expect(describeStuck({ events: [], more: false, queue: EMPTY })).toEqual({
      tone: "good",
      title: "Nothing is stuck",
      text: "An event from Stripe that fails three times stops here until an operator sends it back.",
    });
  });

  it("tells a visitor what the page is for", () => {
    const nothing = describeStuck({ events: [], more: false, queue: null });
    expect(nothing).toMatchObject({ tone: "good", title: "The operator page" });
    expect(nothing.text).toMatch(/^The people who run Evergreen look up customers here/);
    expect(nothing.text).toContain("You only see your own demo account.");
    const one = describeStuck({ events: [event], more: false, queue: null });
    expect(one).toMatchObject({ tone: "bad", title: "1 event is stuck", text: nothing.text });
  });

  it.each([
    [{ events: [event, event], more: false, queue: EMPTY }, "2 events are stuck"],
    [{ events: [event], more: false, queue: { ...EMPTY, waiting: 4 } }, "4 events are stuck"],
    [{ events: [event, event], more: true, queue: null }, "More than 2 events are stuck"],
  ])("counts them", (stuck, title) => {
    expect(describeStuck(stuck).title).toBe(title);
  });
});

it.each([
  [{ ...EMPTY, waiting: 1 }, 1, null],
  [moved("running", 9), 9, "Everything is on its way back to the queue."],
  [moved("completed", 3), 3, "Everything went back and is tried again, which can take 3 minutes."],
  [moved("completed", 9), 3, "It can take 3 minutes"],
  [EMPTY, 3, "It can take 3 minutes"],
  [EMPTY, 5, "The dead-letter queue is empty"],
])("knows where the events are", (queue, minutes, text) => {
  const failed_at = new Date(NOW - minutes * 60_000).toISOString();
  const answer = describeQueue(queue, [makeFailedEvent({ failed_at })], NOW);
  expect(answer?.startsWith(text ?? "") ?? null).toBe(text === null ? null : true);
});

it("explains the errors it knows, and points at the logs for others", () => {
  expect(reasonOf(event)).toBe("Stripe didn't answer or refused the request.");
  expect(reasonOf(makeFailedEvent({ failed_with: "KeyError" }))).toContain("The logs have more");
});

it("keeps the events of a customer together", () => {
  const other = makeFailedEvent({ id: "evt_2", customer_id: null });
  const another = makeFailedEvent({ id: "evt_3" });
  expect(groupByCustomer([event, other, another])).toEqual([
    { customerId: "cus-1", events: [event, another] },
    { customerId: null, events: [other] },
  ]);
});
