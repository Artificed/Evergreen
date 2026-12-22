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
| `active` on Pro, after Stripe had canceled a Team plan like that | The features of Pro and Team |
| `incomplete`, `incomplete_expired`, `paused` | None |

After a new subscription or a change of plan, the list needed between 1 and 8 seconds to catch up. Stripe sends `entitlements.active_entitlement_summary.updated` when it does, but no such event came after the last retry.

## Options

- Give a customer whatever the entitlements list
- Ignore the entitlements and keep the features of each plan in our own code
- Let the status decide whether a customer has paid access, and give the features of their plan that Stripe also lists

## Choice

The status decides. A customer whose subscription is `canceled`, `unpaid`, `incomplete`, `incomplete_expired` or `paused` has the free plan, even when Stripe still lists features for them. The 7 days of grace and the read only access after them are rules in our `domain` package.

With a paid plan, a customer gets each feature that is in the plan and on Stripe's list. The list alone isn't enough, because it can still have features of an earlier plan. A customer who was deleted in Stripe has no list anymore, and gets the free plan because Stripe cancels the subscription.

## Downside

A customer who just paid gets the limits of the new plan first and its features a few seconds later. Moving a feature to another plan has to happen in `domain/plans.py` and in Stripe, which `create_catalog.py` does from the same file, and it reaches existing customers at the start of their next billing period.
