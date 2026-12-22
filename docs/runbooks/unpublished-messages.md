# A message was not published

The alarm `evergreen-<environment>-unpublished` goes off when the publisher couldn't send a message to the event bus for an hour. The customer's access is right, because it was saved before that. What is missing is everything that listens to the bus, like emails and the late payment workflow.

Nothing is lost yet. The messages stay in the table for 30 days, or 24 hours for a demo customer, and the dead-letter queue remembers for 14 days which ones to look at.

## 1. Find out why

Open CloudWatch Logs Insights, pick the log group `/aws/lambda/evergreen-staging-publisher` and search for errors:

```text
filter level = "ERROR"
| sort @timestamp
```

`error` holds the code from EventBridge, and `event_id` is the Stripe event that the message is about. When there are no errors at all, the publisher didn't run. Check in the Lambda console if its trigger is still enabled.

## 2. Publish them again

Fix the cause first. Then send everything again that was saved around that time:

```sh
eval "$(aws configure export-credentials --format env)"
docker compose run --rm publish-again staging
```

The script reads the dead-letter queue, finds the messages that were saved in the same minutes and moves them to the current time, which sends them through the stream again. Some of them may already have arrived the first time. Listeners check the ID and the version of a message, so a repeat does nothing.

The alarm turns off by itself when the queue is empty.
