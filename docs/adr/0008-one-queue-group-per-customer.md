# 8. The queue handles one event at a time for each customer

Accepted on 22 December 2026.

## Problem

Stripe doesn't promise the order of its events. Two events of the same customer that are handled at the same time could also overwrite each other, while different customers shouldn't have to wait for each other.

## Options

- A normal SQS queue, with a lock for each customer in DynamoDB
- An SQS FIFO queue with one group for everything
- An SQS FIFO queue with one group for each Stripe customer

## Choice

A FIFO queue with the Stripe customer as the group. SQS holds back a customer's next event until the current one is finished, while other customers carry on at the same time. Disputes and test clocks have no customer in their event, so they use their own ID as the group.

High throughput mode is on, so the limits of SQS count for each group instead of the whole queue. After 3 failed tries an event moves to a dead-letter queue, where it stays for up to 14 days and sets off an alert.

## Downside

An event that keeps failing holds up its customer until the third try. After that, the customer's later events go ahead of it, so the processor can't rely on the order and has to ask Stripe for the latest state. CloudWatch can also need up to 15 minutes to see the first message in a queue that has been quiet for more than 6 hours, and the alert is late by the same time.
