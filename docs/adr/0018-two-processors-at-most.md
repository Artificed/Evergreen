# 18. The queue starts two processors at most

Accepted on 22 December 2026.

## Problem

This AWS account can run 10 functions at the same time, for all environments together. A burst of webhooks could start so many processors that nothing is left for the webhook and the API. AWS also doesn't let an account this small reserve anything for one function.

## Options

- No limit
- Reserved concurrency for each function
- A maximum on the trigger between the queue and the processor

## Choice

A maximum of 2 on the trigger, which is the lowest that AWS accepts. Each processor gets up to 5 events and has 30 seconds for them. It doesn't start on an event in the last 15 seconds and gives it back to the queue instead. When an event fails, only that one goes back, and the later events of the same customer are still handled, because the order makes no difference for the access. The rest waits in the queue, where nothing gets lost.

The stream starts one publisher for each shard, and all messages of a day are in the same shard.

## Downside

A big burst takes longer to work through. An event that failed was only tried again after 3 minutes at first, which [decision 46](0046-a-failed-event-is-tried-again-after-ten-seconds.md) changed. The maximum can go up when AWS raises the limit of the account.

The trigger also asks an empty queue for messages, 6 times a minute when it was measured in a preview on 22 December 2026. That's about 260,000 requests a month for each environment, and AWS gives the first million for free.

AWS raised the limit of the account to 1,000 on 22 December 2026, so the load test of phase 10 decides whether the maximum goes up. Stripe's sandbox accepts 25 requests a second, and that limit stays the same.
