# 12. The status decides, and Stripe's entitlements add the features

Accepted on 22 December 2026.

## Problem

The app needs to know whether a customer has paid access and which features they get. Stripe keeps a list of active entitlements for each customer, but its docs don't say what that list shows while a payment is late.

It was checked in a sandbox on 22 December 2026 with test clocks, the plans from `create_catalog.py` and API version `2026-11-18.endive`:

| Subscription | Entitlements |
| --- | --- |
| `trialing`, `active` | Every feature of the plan |
| `active`, set to cancel at the end of the period | Every feature until the period ended, then none |
| `past_due` | Every feature, on every day until the last retry |
| `canceled` by hand, also while it was `past_due` | None, within 4 seconds |
| `canceled` by Stripe after the last retry | Every feature, still there 25 days later |
| `incomplete`, `incomplete_expired`, `paused` | None |

After a new subscription or a change of plan, the list needed between 1 and 8 seconds to catch up. Stripe sends `entitlements.active_entitlement_summary.updated` when it does, but no such event came after the last retry.

## Options

- Give a customer whatever the entitlements list
- Ignore the entitlements and keep the features of each plan in our own code
- Let the status decide whether a customer has paid access, and take only the features from the entitlements

## Choice

The status decides. A customer whose subscription is `canceled`, `unpaid`, `incomplete`, `incomplete_expired` or `paused` has the free plan, even when Stripe still lists features for them. The 7 days of grace and the read only access after them are rules in our `domain` package.

The features of a paid plan come from the entitlements, so moving a feature to another plan is a change in Stripe's catalog.

## Downside

A customer who just paid gets the limits of the new plan first and its features a few seconds later. A feature that is added to a product in Stripe reaches existing customers at the start of their next billing period.
