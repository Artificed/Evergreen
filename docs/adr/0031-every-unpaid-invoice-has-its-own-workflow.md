# 31. Every unpaid invoice has its own workflow

Accepted on 22 December 2026.

## Problem

A customer who pays late gets an email right away, a reminder on day 3 and a last email on day 7. All of that has to stop when the payment succeeds or the subscription ends, and the messages that start it can arrive twice or in the wrong order.

## Options

- A job that looks for late customers every night
- A workflow in Step Functions for each customer
- A workflow in Step Functions for each unpaid invoice

## Choice

A workflow for each unpaid invoice, with the invoice's ID as its name. Step Functions doesn't start a second one with the same name for 90 days, so a repeated message changes nothing. Before every email the workflow looks at the customer again, and it ends when this invoice isn't the late one anymore.

The workflow only writes the emails and saves each step. The moment when a customer becomes read only still comes from the [first unpaid invoice](0014-grace-starts-with-the-first-unpaid-invoice.md), so the access is right even when a workflow fails.

A property test plays random histories of a late payment with repeats, crashes and a random order, and every email has to come exactly once.

## Downside

A workflow keeps the steps that it started with, so an older version can still run for up to 7 days after a release. A run that goes through all 7 days has 9 steps, and AWS only gives the first 4,000 a month for free.
