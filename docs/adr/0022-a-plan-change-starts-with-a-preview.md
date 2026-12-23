# 22. A plan change starts with a preview, and only one runs at a time

Accepted on 22 December 2026.

## Problem

Before an upgrade, customers have to see exactly what they pay today. That price depends on the second it's calculated for. A customer with two open tabs can also send two changes at the same moment, and Stripe accepts both of them, which was tried in the sandbox on 22 December 2026.

## Options

- Change the plan right away and show the price afterwards
- Calculate the price in our own code
- Ask Stripe for a preview first, and let the change refer to it

## Choice

`POST /v1/subscription/preview` gets the price from Stripe and saves it for 15 minutes, together with the time it was calculated for and a fingerprint of the subscription. `POST /v1/subscription/change` only accepts the ID of that preview. It sends the same time to Stripe, so the invoice has the amount that the customer saw. When the subscription has another fingerprint by then, or the customer's clock moved by 15 minutes or more, the change is refused.

A row in the table makes sure that only one checkout, change or cancellation of a customer runs at a time, and a second one gets a 409. The row only counts for a minute, so a crash can't block the customer for longer.

## Downside

A change takes two requests. When somebody changes the subscription in the Stripe Dashboard between our last check and our update, we don't notice it.
