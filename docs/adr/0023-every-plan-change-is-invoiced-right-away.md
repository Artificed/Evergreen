# 23. Every plan change is invoiced right away

Accepted on 22 December 2026.

## Problem

A customer who moves to a cheaper plan already paid for the rest of the month. Stripe can keep that amount for the next invoice or make an invoice for it at once. When it was kept for the next invoice, the preview of the following upgrade showed $20.32 and Stripe charged $40.65, in the sandbox on 22 December 2026 with API version `2026-11-18.endive`.

## Options

- Invoice upgrades at once, and keep the rest for the next invoice
- Move to the cheaper plan at the end of the month
- Invoice every change at once

## Choice

Every change is invoiced at once. A more expensive plan is paid on the spot, and a cheaper one leaves a credit that Stripe uses for the next invoices. The preview shows both. An upgrade during the trial ends the trial.

When the card is declined, the customer keeps the old plan and gets a link to pay. Stripe forgets the change if that takes longer than 23 hours.

## Downside

The credit doesn't go back to the card. Each move to a cheaper plan also adds an invoice with a negative amount to the list.
