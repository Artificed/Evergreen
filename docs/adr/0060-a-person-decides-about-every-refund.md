# 60. A person decides about every refund

Accepted on 24 December 2026.

## Problem

Customers want to ask the assistant for their money back. Somebody will try to trick it, and money that was sent back is gone.

## Options

- The assistant pays small amounts back by itself
- The assistant asks, an operator approves, and the API pays
- The assistant asks, an operator approves, and a function of its own pays

## Choice

The assistant can only ask. Python accepts the request when the invoice belongs to this account, was paid in the last 14 days, wasn't asked for before and covers the amount. Money that already came back as credit for a smaller plan doesn't count, also when the plan gets smaller between the request and the approval. A customer who names a bigger amount than that gets no request at all, so "refund me $500" doesn't turn into a request for $10.

An operator then sees the question, the answer and all the facts that the assistant had, and approves or rejects it. Visitors approve the refunds of their own demo account, because nobody else would.

The approval goes over the event bus to the function `refunder`. It's the only one with a Stripe key that can give money back, and nothing from the internet reaches it. It looks for an earlier refund of the same request first, so a repeat doesn't pay twice. Two functions at the same moment don't either, because the idempotency key only changes every hour. The money goes back with a [credit note](https://docs.stripe.com/invoicing/dashboard/credit-notes), so the invoice shows it too.

## Downside

The money arrives some seconds after the approval. When Stripe refuses it, the request stays approved, and somebody has to look at [the queue for failures](../runbooks/failures.md). There is one more key to make by hand.
