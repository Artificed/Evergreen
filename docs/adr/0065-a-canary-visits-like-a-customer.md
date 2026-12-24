# 65. A canary visits like a customer

Accepted on 24 December 2026.

## Problem

The site has hours without a visitor, so nobody would notice that something stopped working. A new release needs requests too, because it can't show an error without them.

## Options

- CloudWatch Synthetics, which opens the page in a real browser
- A function that calls the parts of Evergreen directly
- A function that only uses the public addresses, like a visitor and like Stripe

## Choice

A small function, the canary, runs every 15 minutes on staging and production. It comes back to its demo account with a cookie, like a browser. Then it sends a signed test event twice, waits until the timeline shows it once, and checks that a free account can't use a paid feature. It has the secret that signs the events and one row of its own in the table. Everything else goes through the same addresses as for a visitor, with the same limits.

The first run after midnight UTC starts the demo account for the day, because all 50 accounts of that day are still free then. It skips a day on its test clock, and the canary waits for the event that Stripe sends about it. That shows once a day whether Stripe still reaches Evergreen.

While a new release gets its traffic, the pipeline runs the canary of that release again and again. It shares the account with the runs of the schedule, even when both run at the same moment. A failed run brings the old release back. A preview has no schedule, and its canary runs once after every deployment.

Lambda tries a failed run two more times. The alert goes off when all three failed, or when the canary didn't run at all.

Synthetics costs $0.0012 for each run in December 2026, which is about $3.50 a month for one environment at this rhythm.

## Downside

The canary doesn't open the page, so only the browser tests in the pipeline notice a mistake there. It can't subscribe either, because Stripe's payment page needs a browser, so it only knows the free plan. It uses one of the 50 demo accounts of each day.
