# 54. Production has its own AWS account

Accepted on 23 December 2026.

## Problem

Everything in an AWS account shares the same limits, like [1,000 functions at the same time](https://docs.aws.amazon.com/lambda/latest/dg/lambda-concurrency.html). A load test on staging would take from the same 1,000 as the live site. Names and permissions are also all that keeps two environments in one account apart, and they don't stop an admin who deletes the wrong thing.

## Options

- One account for everything
- One account for production, and one for staging and the previews
- An account for each environment

## Choice

Production has its own account, and staging and the previews share the other one. Both belong to one organization in [AWS Organizations](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_introduction.html), which costs nothing and puts them on one bill. `infrastructure/bootstrap` is applied in each account with only the environments that live there, so production's encryption key, state and deploy role don't exist anywhere else.

The two account IDs are GitHub secrets, and each job logs in to the account of its environment. All of this was done before the first release, because CloudFront would give the site a new address in another account.

## Downside

A change in `infrastructure/bootstrap` has to be applied twice by hand. Staging and the previews are in the account that manages the organization, and AWS [advises to keep that one empty](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_best-practices_mgmt-acct.html).
