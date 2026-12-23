# 47. Experiments use the real queue

Accepted on 23 December 2026.

## Problem

A visitor can send the last event 10 more times, send every event of the last month again in a random order, and crash the processor in the middle of an event. That only proves something when these events go the same way as real ones. It also must not reach another account, or send so many requests that Stripe's sandbox suffers from it.

## Options

- Let Stripe send the events again
- Sign them ourselves and send them to the webhook function
- Put the saved events back into the queue

## Choice

The API puts them back into the queue, and the processor handles them with the same code as a new event. Stripe can only send an event again [from its Dashboard and its command line tool](https://docs.stripe.com/webhooks#manual-retries), so the page can't ask for that. A signature of our own would prove nothing, because the webhook function has checked Stripe's signature before it saved the event.

- **Send again:** The processor sees that the event is done and only counts the repeat.
- **Shuffle:** Repeats would be refused here too, and then the order would never matter. So these messages carry a mark, and the processor applies each event as if it were new. A new card in an old event doesn't count again, because that would set off a payment.
- **Crash:** The API changes a note on the customer at Stripe, and Stripe sends a real event about it. The processor stops after it has asked Stripe and before it saves anything. It only does that once, and only on the first try of an event, so no event runs out of tries because of it.

One row for each customer counts the messages that were handled, in the same transaction as the change they made. A message that arrives twice counts once. Only one experiment of a customer runs at a time, with 50 events at most, and a demo account can start 20 of them.

## Downside

The processor has a few lines that only the demo needs. A shuffle also makes a new version and a new timeline entry for every event, and asks Stripe about four times for each of them.
