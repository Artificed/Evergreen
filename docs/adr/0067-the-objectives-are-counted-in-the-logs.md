# 67. The objectives are counted in the logs

Accepted on 24 December 2026.

## Problem

Three things matter to a business that uses Evergreen: Stripe's webhooks are accepted, a payment changes the access quickly, and the app gets a quick answer when it asks for the access. Each of them needs a goal and a number that shows whether it's met.

## Options

- The objectives of CloudWatch Application Signals, which the AWS provider for Terraform can't create in December 2026
- The metrics that API Gateway and Lambda already have
- Metrics that the code sends itself
- Metrics that CloudWatch counts in the logs

## Choice

CloudWatch counts them in logs that exist anyway:

| Promise | Goal | Counted in |
| --- | --- | --- |
| Valid webhooks get a 200 | 99.9% | The access log of API Gateway |
| Events change the access of their customer within 60 seconds | 99.5% | The log of the processor |
| Access checks answer in less than 200 milliseconds | 99% | The access log of API Gateway |

A good event counts as 1 and a bad one as 0 in the same metric. Its average is the share of good events, and its number of samples says how many there were.

API Gateway sees what Stripe and the callers see, also when a function doesn't start or a request is refused because there are too many. That's why a 429 and every 5xx is bad. A 400 for a wrong signature and a 401 for a login that is over are right answers, so they don't count.

An event that the processor gives up is bad too. An event that a visitor sends again with one of the three buttons doesn't count, because it changed the access before.

The goals and the patterns are in `infrastructure/modules/evergreen/objectives.tf`. Staging and production are measured, and previews aren't.

## Downside

The numbers start on the day that the metric is created, and they can't look further back. The site has few visitors, so most of the events come from [the canary](0065-a-canary-visits-like-a-customer.md). An event that was given up and is sent back later counts as bad twice.

When the wrong signing secret is saved, every webhook gets a 400 and this doesn't notice. The canary does within a day, because it waits for an event from Stripe.
