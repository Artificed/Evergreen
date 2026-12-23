# 46. A failed event is tried again after ten seconds

Accepted on 23 December 2026.

## Problem

An event that failed stayed hidden for 3 minutes before the next try, because AWS advises to hide a message for six times as long as the function may run. Most failures are over sooner, like a timeout at Stripe, and the customer's other events have to wait behind the one that failed.

When every event of a batch failed, the processor also ended with an error. Lambda then slows down the whole queue, so one customer with a broken event could hold up everybody else.

## Options

- Keep the 3 minutes for every try
- Hide messages for a shorter time in general
- Shorten the wait of the one message that failed

## Choice

The processor shortens the wait after the first failed try to 10 seconds. The second retry still comes after 3 minutes. After the third failed try there is no wait at all, so SQS moves the event to the dead-letter queue right away and the customer's other events can go on. A function that crashes or takes too long can't shorten anything, so its events come back after 3 minutes.

The processor always gives AWS the list of events that failed, also when that is every event of the batch. [Lambda doesn't slow down the queue](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-errorhandling.html) after an answer like that.

## Downside

When Stripe is down, an event has used up its tries after about 3 minutes instead of 6. The function's own error count also stays at zero while events fail, so only the logs and the alarm on the dead-letter queue show it.
