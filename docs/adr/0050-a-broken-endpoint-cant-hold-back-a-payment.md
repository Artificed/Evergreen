# 50. A broken endpoint can't hold back a payment

Accepted on 23 December 2026.

## Problem

Stripe makes a draft of the invoice when a new month starts and charges it about an hour later. In between it sends `invoice.created` to every webhook endpoint that listens to it. When one of them doesn't answer, Stripe [waits up to 72 hours](https://docs.stripe.com/billing/subscriptions/webhooks) with the payment.

On 23 December 2026 the endpoint of a closed preview was still in the sandbox, and a demo customer's payment moved 3 days ahead.

## Options

- Listen to the event and make sure that every endpoint always answers
- Don't listen to it

## Choice

No endpoint listens to `invoice.created`. Evergreen had no use for it, because a draft isn't saved and changes nothing for the customer. The payment has events of its own, and Stripe [sends those again](https://docs.stripe.com/webhooks#automatic-retries) when an endpoint doesn't answer. It does that for up to 3 days with real payments, and three times within a few hours in a sandbox.

`connect-stripe` can now also take the endpoint of a closed preview away.

## Downside

Something that is paid by usage has to be added to the draft before the hour is over, and that needs the event again.
