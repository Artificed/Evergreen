# An event is in the dead-letter queue

The alarm `evergreen-<environment>-events-dead-letters` goes off when an event has failed 3 times. The customer's other events carry on, but this change is missing until the event is handled.

Nothing is lost yet. The message stays in the dead-letter queue for 14 days, and the event itself stays in the table for 30 days.

## 1. See which events failed

```sh
name=evergreen-staging-events-dead-letters.fifo
queue=$(aws sqs get-queue-url --queue-name "$name" --query QueueUrl --output text)
aws sqs receive-message --queue-url "$queue" --max-number-of-messages 10 --visibility-timeout 30 \
  --message-system-attribute-names MessageGroupId --query 'Messages[].[Body, Attributes.MessageGroupId]'
```

Each line has the event's ID, its type and its Stripe customer.

## 2. Find out why

Open CloudWatch Logs Insights, pick the log groups that start with `/aws/lambda/evergreen-staging-`, and search for the event's ID:

```text
filter event_id = "evt_..."
| sort @timestamp
```

The same error for many customers points to a bad release or a problem at Stripe or AWS. An error for one customer points to something in that customer's data.

## 3. Send it back

Fix the cause first, because the event goes straight back to the dead-letter queue otherwise.

```sh
arn=$(aws sqs get-queue-attributes --queue-url "$queue" --attribute-names QueueArn --query Attributes.QueueArn --output text)
aws sqs start-message-move-task --source-arn "$arn"
```

The alarm turns off by itself when the queue is empty.
