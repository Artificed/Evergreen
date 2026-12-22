# 15. The customer's version is read before Stripe is asked

Accepted on 22 December 2026.

## Problem

The queue hands out one event at a time for each Stripe customer, but disputes and test clocks have a group of their own. When a test clock moves, its own event and the customer's other events are handled at the same moment. A worker that asked Stripe first and saves last would write an old state over a newer one.

## Options

- Rely on the order of the queue
- Compare when Stripe last changed the subscription
- Lock the customer while an event is handled
- Give the customer a version, and only save when nobody else saved in between

## Choice

Every customer has a version that goes up by one with each change. The processor reads the version, asks Stripe for the latest state, and saves on the condition that the version is still the same. If it isn't, the write is refused and the processor starts over with the new version. After the third time the event goes back to the queue.

The version has to be read first. If Stripe is asked first, an old answer can be saved with a new version. The property test has a slow worker that finds exactly this mistake.

Stripe's subscriptions have no field that says when they last changed, so there is nothing to compare. A lock needs its own rules for a worker that crashes while it holds the lock.

## Downside

Two events of one customer at the same moment cost another round of requests to Stripe.
