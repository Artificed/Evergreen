# 55. Every environment shares one Stripe sandbox

Accepted on 23 December 2026.

## Problem

The live demo only takes test payments, so production needs a Stripe sandbox too. A sandbox for each environment would keep them completely apart, but Stripe's Dashboard only offers more of them after the account has been activated for real payments.

## Options

- Activate the account for real payments
- Open a second Stripe account, which comes with its own sandbox
- Let production use the sandbox of staging and the previews

## Choice

All environments use the same sandbox. Production and staging each have their own webhook endpoint and signing secret there. An environment skips the events of customers that it doesn't know, and the nightly cleanup only deletes test clocks that start with the name of its environment.

## Downside

Every environment gets the events of all the others. When the endpoint of a preview is broken, Stripe [waits up to 10 seconds](https://docs.stripe.com/checkout/fulfillment) before it sends a visitor of the live site back from the payment page.

They also share Stripe's [rate limit](https://docs.stripe.com/rate-limits) and the same two restricted keys, so a leaked key has to be replaced in every environment.
