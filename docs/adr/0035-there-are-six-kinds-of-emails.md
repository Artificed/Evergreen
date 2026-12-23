# 35. There are six kinds of emails, and they go into a fake inbox

Accepted on 22 December 2026.

## Problem

Customers of a billing system get emails about their payments. The demo has no real addresses, but a visitor should see which emails there would have been and when.

## Options

- Let Stripe send its own emails
- Write an email for every event
- Write a few kinds of emails from the changes that were saved

## Choice

`GET /v1/inbox` lists the emails with the newest first. There are six kinds:

| Kind | When | Written by |
| --- | --- | --- |
| `payment_failed`, `payment_reminder`, `read_only` | On days 0, 3 and 7 of a late payment | The late payment workflow |
| `payment_received` | After an invoice of more than $0 was paid | `notifier` |
| `trial_ending` | 3 days before a trial ends, unless it was cancelled | `notifier` |
| `subscription_ended` | When a subscription ends, and it says if a missing payment was the reason | `notifier` |

The function `notifier` listens to the event bus. Stripe also says that a trial ends soon when an upgrade ends it early, and then there is no email. The texts are in `backend/src/evergreen/domain/emails.py`, without any HTML and with every day in UTC.

## Downside

A payment that reaches Stripe while a reminder is being written comes too late to stop it. When a customer ends a subscription and starts another one before the first event was handled, the email about the end is missing.
