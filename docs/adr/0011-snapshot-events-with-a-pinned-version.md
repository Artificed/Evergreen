# 11. Stripe sends full events in a pinned version

Accepted on 22 December 2026.

## Problem

Stripe can send an event in two formats. A snapshot event has a copy of the whole object in one API version, while a thin event only has its ID. Stripe advises thin events for new integrations.

## Options

- Snapshot events in the default version of the Stripe account
- Snapshot events in a version that we choose
- Thin events

## Choice

Snapshot events, with the API version pinned on the webhook endpoint. The queue needs the customer of every event, and a thin event about a subscription or an invoice doesn't have it. The webhook function would have to ask Stripe before it could answer. The timeline also shows what Stripe sent at that moment.

The processor still asks Stripe for the latest subscription, and doesn't trust the status inside the event.

## Downside

The stored events hold copies of customer data, so they have to be encrypted and expire after 30 days. Going to a newer API version means testing the events again and running `backend/scripts/connect_stripe.py` again, which thin events wouldn't need.
