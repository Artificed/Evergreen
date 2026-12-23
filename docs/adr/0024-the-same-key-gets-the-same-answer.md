# 24. The same Idempotency-Key gets the same answer for 24 hours

Accepted on 22 December 2026.

## Problem

A customer can click twice, and a browser can send a request again when the answer got lost. Neither should open a second checkout or change the plan twice.

## Options

- Only use Stripe's own idempotency keys
- Save the answers in the app's table
- Use Powertools with a table of its own

## Choice

Every POST that must not happen twice accepts an `Idempotency-Key`. The preview, the portal and the refresh of a session don't, because sending them again changes nothing more. Powertools saves the first answer for 24 hours, and the same key gets it again. A key only counts for one route and one customer, or for one network address when somebody starts a demo. With another body it gets a 422, and while the first request is still running it gets a 409. A request that failed isn't saved, so it can be sent again.

No token is saved there. When the request for a demo account is repeated, the same account gets new tokens.

A plan change also has a key for Stripe that is made from the ID of its preview, so one preview can only be charged once.

## Downside

The header is optional, and a client that leaves it out can open a second checkout, which closes the first page. A saved answer can also be out of date, like the link to a checkout page that closed after an hour.
