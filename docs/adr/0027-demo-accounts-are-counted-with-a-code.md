# 27. Demo accounts are counted with a code instead of the address

Accepted on 22 December 2026.

## Problem

Anybody can start a demo account, and each one creates a customer and a test clock at Stripe and a user in Cognito. There can be 50 new ones a day for everyone and 3 for each IP address, but an IP address is personal data.

## Options

- AWS WAF, which doesn't work with an HTTP API
- A captcha
- Counters in the table

## Choice

The table has two counters for each day. The address goes through HMAC with a secret from SSM and the date, so the table only holds a code that is different every day and can't be turned back into the address without the secret. An IPv6 address counts together with the rest of its /64 network, which is usually one household.

The counters go up before Stripe is asked for anything, and a request that fails gives its place back.

## Downside

People in the same office share one address and its 3 accounts. Somebody with many addresses can use up all 50 for the day. When CloudFront is in front of the API, the visitor's address has to come from another place than now.
