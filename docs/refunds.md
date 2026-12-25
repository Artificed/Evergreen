# Refunds and plan changes

A refund and a plan change can both give money back for the same days. Stripe doesn't connect the two, so [`refunds.py`](../backend/src/evergreen/domain/refunds.py) does. In the examples, a customer has just paid $30 for a month of Team, and Pro costs $10.

## Refund first, then a smaller plan

The customer gets all $30 back and moves to Pro. Stripe still gives $30 of credit for the unused days of Team, which would pay for Pro and leave another $20. That's why the change adds a line to the same invoice:

| Line | Amount |
| --- | --- |
| Unused time on Team | -$30.00 |
| Remaining time on Pro | $10.00 |
| Already refunded | $30.00 |
| **Due today** | **$10.00** |

After a refund of $10, that line is $10 too, and the customer has $10 of credit left.

## Smaller plan first, then a refund

The move from Team to Pro leaves $20 of credit, so only $10 of the payment can still go back to the card. A refund that was requested before the change is checked again when a person approves it.

## Both at the same time

Approving a refund and changing the plan take the same lock of the customer in DynamoDB, so only one of them runs at a time. Both read the invoices from Stripe while they have it, because the table can be a few seconds behind.

Stripe charges a new month about an hour after it starts. The plan can't change in that hour, because it isn't clear yet if the month gets paid.

## What isn't covered

Stripe's invoices only show refunds that have a credit note, like all the ones that Evergreen makes. When a payment was refunded in Stripe's Dashboard without a credit note, or the customer disputed it at the bank, a smaller plan still gives credit for it.

A disputed payment shows up in the customer's timeline without an alert, and the access stays unless Stripe [is set to cancel the subscription](https://docs.stripe.com/billing/subscriptions/cancel#dispute-cancel).

## Tests

- [`test_refunds_and_changes.py`](../backend/tests/domain/test_refunds_and_changes.py) plays 10,000 random orders of refunds, plan changes, declined cards and new months. After every step it checks that the customer didn't get back more than they had paid, and that they didn't pay more than their plans cost.
- [`test_billing_stories.py`](../backend/tests/api/test_billing_stories.py) plays seven stories through the API, with a fake Stripe in every pull request and [with the sandbox](setup.md#3-stripe) after a new API version.
