# An event is in the dead-letter queue

The alarm `evergreen-<environment>-events-dead-letters` goes off when an event has failed 3 times. The customer's other events carry on, and the next one brings their access up to date, because the processor always asks Stripe for the latest subscription. Until then the access can be wrong, and this event is missing in the timeline.

Nothing is lost yet. The message stays in the dead-letter queue for 14 days, and the event itself stays in the table for 30 days.

## 1. See which events failed

The operator page of the environment, at `/operator`, lists them with the customer, the time and the error, up to 3 minutes before they reach the queue. [Setup](../setup.md#4-an-operator) explains how to get a login.

An event can be in the queue without being on that page, when the processor stopped before it could write down the error. The queue itself shows all of them:

```sh
name=evergreen-staging-events-dead-letters.fifo
queue=$(aws sqs get-queue-url --queue-name "$name" --query QueueUrl --output text)
aws sqs receive-message --queue-url "$queue" --max-number-of-messages 10 --visibility-timeout 30 \
  --message-system-attribute-names MessageGroupId --query 'Messages[].[Body, Attributes.MessageGroupId]'
```

Each line has the event's ID, its type and its Stripe customer.

## 2. Find out why

Open CloudWatch > Logs Insights > **Queries**, pick `evergreen-staging/One webhook`, and put the event's ID in. It shows [everything that happened to the event](what-happened.md). Open the last line that says `Could not apply an event`, and `exception_name` has the error:

| Error | What it means |
| --- | --- |
| `StripeFailedError` | Stripe didn't answer or refused the request. `exception` shows the type of error, the HTTP status and Stripe's request ID. A 401 means that the key doesn't work anymore, and a 403 that it misses a permission |
| `UnknownProductError` | The customer has a subscription for a product that isn't one of our plans |
| `OldVersionError` | Other events of this customer were saved at the same moment, three times in a row |
| `OutOfTimeError` | The events before this one took too long |
| `MissingEventError` | The event is in the queue but not in the table |

When there is nothing about the event, the processor didn't start. Search its log group for `KeyNotSavedYetError`, which means that this environment has no Stripe key yet, and for `NotASandboxKeyError`, which means that it has a live one. [Setup](../setup.md#3-stripe) explains how to save it.

The same error for many customers points to a bad release or a problem at Stripe or AWS. An error for one customer points to something in that customer's data.

## 3. Send it back

Fix the cause first, because the event goes straight back to the dead-letter queue otherwise. Then press **Send everything back** on the operator page. This does the same without the page:

```sh
arn=$(aws sqs get-queue-attributes --queue-url "$queue" --attribute-names QueueArn --query Attributes.QueueArn --output text)
aws sqs start-message-move-task --source-arn "$arn"
```

The alarm turns off by itself when the queue is empty.
