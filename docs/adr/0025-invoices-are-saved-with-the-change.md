# 25. Invoices are saved together with the change they belong to

Accepted on 22 December 2026.

## Problem

The customer's page shows every invoice. Stripe's sandbox accepts 25 requests a second, and the processor needs them for the events.

## Options

- Ask Stripe each time somebody opens the page
- Save an invoice from the event about it
- Save the invoices that the processor already gets from Stripe

## Choice

The processor asks Stripe for the newest 50 invoices of a customer with every event, because they decide when the 7 days of grace start. It now also saves each finalized invoice that is new or different, in the same transaction as the access. A fingerprint for each invoice shows which ones changed.

The page reads them from the table with the newest first. The timeline and the messages also have them, but without the links to Stripe's invoice page and PDF, because anybody with such a link can open the invoice.

## Downside

A change to an invoice that isn't one of the newest 50 isn't noticed. A new invoice shows up a few seconds after Stripe made it, and its links stop working after 30 days.
