# 41. The API only answers through the site

Accepted on 22 December 2026.

## Problem

API Gateway also has a public address. Whoever finds it could send a made-up visitor address with each request and get around the limit on demo accounts, and around the firewall when it's turned on.

## Options

- Leave it open
- Let CloudFront sign its requests, which it can't do for API Gateway
- A private API with a load balancer, which has a monthly price
- A secret header

## Choice

CloudFront adds a secret header to every request for the API, and the API answers a request without it with a 403. The Lambda only gets the SHA-256 of the secret, and Terraform makes the secret, so nobody has to know it.

The API also accepts the next secret, so [a leaked one can be replaced](../runbooks/leaked-origin-secret.md) with one deployment and without a break. CloudFront starts to send the next one, and only when it does that everywhere does the API forget the old one.

The webhook stays open, because it checks Stripe's signature.

## Downside

API Gateway still checks and counts a request before the API refuses it, so a flood on that address could use up the rate limits. The secret is also in the Terraform state, which is encrypted and which only the pipeline and the owner can read.
