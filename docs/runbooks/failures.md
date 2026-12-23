# An email, a refund or a late payment step failed

The alarm `evergreen-<environment>-failures` goes off when an email, a refund, the charge of a new card or a step of a late payment failed and trying again didn't help. The customer's access is right, because it doesn't depend on any of these. What can be missing is an email with its entry in the timeline, the money of an approved refund, or the payment of a late invoice, which Stripe tries again by itself after a few days.

Nothing is lost yet. The message stays in the queue for 14 days.

## 1. Find out why

```sh
name=evergreen-staging-failures
queue=$(aws sqs get-queue-url --queue-name "$name" --query QueueUrl --output text)
aws sqs receive-message --queue-url "$queue" --max-number-of-messages 10 --visibility-timeout 30 \
  --message-attribute-names All --query 'Messages[].[Body, MessageAttributes]'
```

| What is in the message | What failed |
| --- | --- |
| `requestContext` | A function, three times in a row. `functionArn` says which one, and `responsePayload` has the error |
| `"source": "aws.states"` | The workflow of a late payment. `name` is the ID of the invoice |
| `SCHEDULE_ARN` | EventBridge Scheduler couldn't start the watcher, and `ERROR_MESSAGE` says why |
| Only `RULE_ARN` and `TARGET_ARN` | EventBridge couldn't start the function in `TARGET_ARN`, and `ERROR_MESSAGE` says why |

The message about a workflow has no reason in it. Open CloudWatch Logs Insights, pick the log groups `/aws/lambda/evergreen-staging-reminder` and `/aws/lambda/evergreen-staging-timer`, and search for errors:

```text
filter level = "ERROR"
| sort @timestamp
```

`errorType` has the error:

| Error | What it means |
| --- | --- |
| `StripeFailedError` | Stripe didn't answer or refused the request. `errorMessage` shows the type of error, the HTTP status and Stripe's request ID. A 401 means that the key doesn't work anymore, and a 403 that it misses a permission |
| `KeyNotSavedYetError`, `NotASandboxKeyError` | The function has no Stripe key yet, or a live one. [Setup](../setup.md#3-stripe) explains how to save it. Refunds have [a key of their own](../adr/0060-a-person-decides-about-every-refund.md) |
| `OldVersionError` | Other events of this customer were saved at the same moment, five times in a row |
| `ClientError` | AWS refused a request, and `errorMessage` shows which one |

## 2. Try it again

Fix the cause first. Then try everything again that is in the queue:

```sh
eval "$(aws configure export-credentials --format env)"
docker compose run --rm try-again staging
```

A function gets the same message once more, and a workflow goes on with the step that failed. Nothing happens twice, because every email is only written once, a refund looks for itself at Stripe first, and an invoice that was paid in the meantime isn't charged again. A workflow can only go on in the first 14 days after it failed.

When Stripe had a problem of its own (a 500), wait for the next full hour before trying a refund again, because Stripe repeats its last answer until then.

Until a refund has worked, its customer reads that it was approved and that Stripe is sending the money back.

The alarm turns off by itself when the queue is empty.
