# 14. Grace starts with the first unpaid invoice, on the customer's own clock

Accepted on 22 December 2026.

## Problem

A customer who pays late keeps everything for 7 days and can only read after that. This depends on the time, while events can arrive late, twice or in the wrong order. Demo customers also live on a Stripe test clock, which runs ahead of the real time.

## Options

For the start of the 7 days:

- The moment the first event about the failed payment arrives
- The start of the billing period that wasn't paid
- The moment Stripe finalized the first invoice that wasn't paid

For the time it's compared with:

- The real time
- The time in the event
- The customer's own time, which is the test clock for a demo customer and the real time for everybody else

## Choice

The 7 days start when the first of the unpaid invoices in a row was finalized. Stripe finalizes the invoice of a renewal an hour after the period starts and charges it in the same moment, so this is the time of the first failed payment. It comes from Stripe together with the subscription and stays the same in whatever order the events arrive. The start of the period counts when Stripe has no such invoice.

The processor reads the test clock with the subscription and uses the customer's own time. The time in an event is no help here, because most events keep the real time when a test clock moves.

No event arrives at the moment the 7 days are over. The table therefore keeps what the decision was made from, and everything that reads the access decides again with the same function. The saved access says until when it's valid.

## Downside

A late customer costs one more request to Stripe for the invoices. The saved access can be out of date after `valid_until`, so nobody can read that row without the function in `domain`.
