# 36. One jump of the test clock reaches the next payment

Accepted on 22 December 2026.

## Problem

A visitor can skip a day, a week or to the next payment. Stripe makes the invoice when the new month starts but only charges it about an hour later, so a clock that stops at the renewal shows an invoice that nobody tried to pay yet. A clock also can't move again before it has arrived.

## Options

- Jump to the renewal, wait until the clock is there, and jump one more hour
- Jump once, to an hour and five minutes after the renewal

## Choice

One jump. Stripe goes through everything on the way in the right order, so it makes the invoice, waits for its hour and charges the card. In the sandbox on 22 December 2026 such a jump took between 15 and 28 seconds, and the slowest jump of a week took 71 seconds.

`POST /v1/demo/time` answers right away with the time that the clock moves to, and `GET /v1/me` has it in `moving_to` until the clock is there. Another jump gets a 409 until then. After 10 minutes `moving_to` goes away, even when Stripe never said that the clock arrived.

## Downside

The customer's clock is always an hour past the renewal afterwards. The events of a long jump all arrive within a few seconds, so everything that listens has to cope with days that pass at once.
