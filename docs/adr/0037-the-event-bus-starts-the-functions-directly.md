# 37. The event bus starts functions directly, and one queue keeps what failed

Accepted on 22 December 2026.

## Problem

Three functions listen to the event bus. A message that can't be handled must not get lost, somebody has to hear about it, and it has to be possible to try it again.

## Options

- A queue in front of every function
- Start the functions directly, each with its own dead-letter queue
- Start the functions directly, with one queue for everything that failed

## Choice

EventBridge starts the functions directly. Each rule only lets through the messages that its function needs, so the watcher doesn't run for customers who pay on time. When a function fails, Lambda tries two more times and then puts the message into the queue `evergreen-<environment>-failures`. The same queue gets what EventBridge and its Scheduler couldn't deliver, and every late payment workflow that failed.

One alarm watches that queue. `backend/scripts/try_again.py` sees where each message came from, and either starts the right function again or lets the workflow go on with the step that failed.

A queue in front of every function could also limit how many of them run at once. But Lambda would then ask three more queues for messages all day, and [one of them already takes about 260,000 requests a month](0018-two-processors-at-most.md).

## Downside

Only the two processors at the start limit how many of these functions run at once. AWS also doesn't promise to report every workflow that failed, so one could be missing in the queue. That customer would get no more emails, but the access would still be right.
