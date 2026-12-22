# 13. Products have the same IDs in every sandbox

Accepted on 22 December 2026.

## Problem

Stripe gives a new product, price or feature a random ID, so they would be different in each sandbox. The processor has to know which plan a subscription is for, and setting up a new sandbox should be one command without any settings to copy.

## Options

- Save the IDs of each sandbox in the settings of its environment
- Write the name of the plan in the metadata of each product
- Choose the product IDs ourselves, like `evergreen_pro`

## Choice

We choose the product IDs. Prices and features can't get an ID of our own, so they have a lookup key like `evergreen_pro_monthly` or `export`.

The plans are written down in `domain/plans.py`, and `backend/scripts/create_catalog.py` makes a sandbox match them. It only creates or changes what is different, so it can run again at any time, also after it stopped halfway. A subscription for a product that isn't ours ends up in the dead-letter queue instead of getting some plan.

## Downside

Stripe doesn't allow a new amount on an existing price. When a plan gets a new amount, the script makes a new price and retires the old one, and customers who already subscribed keep paying the old amount until somebody moves them.
