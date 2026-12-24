# 66. A nightly comparison finds what the events missed

Accepted on 24 December 2026.

## Problem

The processor only looks at a customer when an event arrives. When an event gets lost, is handled wrongly, or somebody deletes a row, the access stays wrong until the next event of that customer, which can take a month.

## Options

- Ask Stripe for the events of the last day and handle those that are missing
- Compare every account with Stripe, and send an alert so that a person can fix it
- Compare every account with Stripe and correct it

## Choice

Every night, the function `reconciler` goes through all accounts and asks Stripe for the same things as the processor: the subscriptions, the features, the test clock and the newest invoices. The same code works out what should be saved, so the two can't have different rules. It also notices when a row is missing, like the profile or a lookup, and Stripe's test clocks show it a subscriber who isn't in the table at all.

An event that is still on its way looks like a difference too. That's why an account that is different gets a second look after 90 seconds. It's only corrected when it's still different and nothing was saved for it in between.

A correction is saved like an event, in one transaction with the next version, an entry in the timeline and a message. The emails and the workflow of a late payment follow from that message, and none of them can happen twice.

Every correction sends an alert, because an event was missed or handled wrongly. It counts as soon as it's saved, even when the comparison breaks after it. An account that couldn't be compared counts as well, and a night without a comparison sends an alert too.

## Downside

One function looks at the accounts one after the other. That works for some hundred of them within its 10 minutes, and more would need a queue. A correction knows what is different, but not why, so [a person still has to find the reason](../runbooks/different-from-stripe.md). An email that only starts with an event, like the one three days before a trial ends, stays unsent, and a missed event about a new card isn't noticed. The alarm stays on for a day, so a second bad night in a row doesn't send another alert.
