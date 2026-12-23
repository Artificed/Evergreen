# 28. The daily cleanup asks Stripe and Cognito what is old

Accepted on 22 December 2026.

## Problem

A demo account ends after 24 hours. DynamoDB deletes its rows by itself, but the test clock at Stripe and the user in Cognito stay, and without the rows nothing in the table knows about them anymore.

## Options

- Delete them when the rows expire, with the table's stream
- Keep a list of them in the table
- Ask Stripe and Cognito for everything that is old

## Choice

EventBridge Scheduler starts a function every night. It lists the environment's test clocks and demo users and deletes those that are older than 25 hours. The name of a clock starts with its environment, like `evergreen/staging/`, so the clocks of other environments stay. Stripe deletes the customer and cancels the subscription together with the clock.

When one of them can't be deleted, the function goes on with the others and fails at the end. Lambda then runs it again up to two times, and an alarm sends an email when all three runs failed. The next night finds whatever is still there.

## Downside

An account can stay at Stripe and in Cognito for up to 49 hours. The clocks of a removed preview stay until Stripe deletes them by itself after 30 days.
