# 33. Evergreen's own steps are saved like Stripe's events

Accepted on 22 December 2026.

## Problem

A reminder isn't an event from Stripe, but the customer's page has to notice it and show it in the timeline. Each email may also only be written once, even when a function crashes halfway or gets the same message twice.

## Options

- Only save the email
- Keep a second list for these steps, and let the page put both lists together
- Save every step in the same way as an event from Stripe

## Choice

Every step is saved like an event, in one transaction. The customer gets the next version, the access is decided again, the timeline gets an entry, the event bus gets a message and the inbox gets the email. A row that starts with `DONE#` remembers the step in the same transaction, so a repeat finds it and saves nothing.

`source` says for each entry if it came from `stripe` or from `evergreen`. The functions on the event bus only listen to messages from Stripe, so one step can't set off the next.

The entry and the email have the day on which the step was due on the customer's clock, so the dates are right after a jump over several days too.

## Downside

The timeline is sorted by the time when an entry was saved. After a long jump, a reminder of day 3 can be above an event of day 7, and whoever shows the list has to sort it by `at`.
