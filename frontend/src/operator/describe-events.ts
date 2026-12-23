import type { Summary } from "@/account/account-state";
import { type FailedEvent, LONGEST_WAIT, type Queue, wereJustSentBack } from "@/operator/queries";

export type Stuck = { events: readonly FailedEvent[]; more: boolean; queue: Queue | null };

const REASONS: Readonly<Record<string, string>> = {
  ClientError: "AWS refused a request.",
  OldVersionError: "Other events of this customer were saved at the same moment.",
  OutOfTimeError: "The events before it took too long.",
  StripeBusyError: "Stripe got too many requests at once.",
  StripeFailedError: "Stripe didn't answer or refused the request.",
  UnknownProductError: "The customer has a product that isn't one of our plans.",
};

export const reasonOf = ({ failed_with }: FailedEvent) =>
  REASONS[failed_with] ?? "Something unexpected went wrong. The logs have more about this event.";

export const countStuck = ({ events, queue }: Stuck) =>
  Math.max(events.length, queue?.waiting ?? 0);

const VISITOR =
  "Operators are the people who run Evergreen. They look up customers here, see what happened, and repeat what failed. You only see your own demo account.";

export function describeStuck(stuck: Stuck): Summary {
  const count = countStuck(stuck);
  if (count === 0) {
    return stuck.queue
      ? {
          tone: "good",
          title: "Nothing is stuck",
          text: "Every event from Stripe went through.",
        }
      : { tone: "good", title: "The operator page", text: VISITOR };
  }
  const events = count === 1 ? "event is" : "events are";
  return {
    tone: "bad",
    title: `${stuck.more ? "More than " : ""}${count} ${events} stuck`,
    text: stuck.queue ? "Find out why before you send anything back." : VISITOR,
  };
}

export function describeQueue(
  queue: Queue,
  events: readonly FailedEvent[],
  now: number,
): string | null {
  if (queue.last_move?.status === "running") {
    return "Everything is on its way back to the queue.";
  }
  if (queue.waiting > 0) {
    return null;
  }
  if (wereJustSentBack(queue, now)) {
    return "Everything went back and is tried again, which can take 3 minutes. An event leaves this list when it works.";
  }
  return events.some(({ failed_at }) => now - Date.parse(failed_at) < LONGEST_WAIT)
    ? "It can take 3 minutes until a failed event can be sent back."
    : "The dead-letter queue is empty, so there's nothing to send back.";
}

type Group = { customerId: string | null; events: FailedEvent[] };

export function groupByCustomer(events: readonly FailedEvent[]): Group[] {
  const groups = Map.groupBy(events, ({ customer_id }) => customer_id);
  return [...groups].map(([customerId, theirs]) => ({ customerId, events: theirs }));
}
