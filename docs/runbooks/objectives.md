# Errors use up the budget too fast

One of these alarms went off on production. The fast ones look at the last hour, and the slow ones at the last 24 hours. [How they are measured](../adr/0067-the-objectives-are-counted-in-the-logs.md) and [when they go off](../adr/0068-an-alert-means-that-the-error-budget-is-used-too-fast.md) is in the decision records.

| Alarm | What the customers notice |
| --- | --- |
| `evergreen-production-webhooks-fast`, `-slow` | Stripe can't deliver its events, so the access changes late. In a sandbox, Stripe [tries three more times](https://docs.stripe.com/webhooks#automatic-retries) within a few hours, and [the nightly comparison](different-from-stripe.md) finds what is still missing after that |
| `evergreen-production-changes-fast`, `-slow` | Somebody has paid and can't use the plan yet, or has cancelled and still can |
| `evergreen-production-access-fast`, `-slow` | The app waits too long when it asks what a customer can use |

## 1. Look at the dashboard

The dashboard `evergreen-production-overview` in CloudWatch shows all alarms and when the errors started. When other alarms are on too, their runbooks are closer to the cause. When the errors started with a release, [go back to the one before](bad-release.md) first and look for the reason after that.

## 2. Find the errors

Open CloudWatch Logs Insights and search the time of the errors.

**Webhooks**, in the log group `/aws/vendedlogs/apigateway/evergreen-production-http`:

```text
filter route = "POST /webhooks/stripe" and status not in ["200", "400"]
| stats count() as webhooks by status, integrationError, bin(5m)
```

| `status` | What is wrong |
| --- | --- |
| `429` | More than 50 webhooks arrived in a second, or somebody else floods the address |
| `500` | The event couldn't be stored or queued. `Could not store or queue an event` in `/aws/lambda/evergreen-production-webhook` has the reason |
| `502`, `503`, `504` | The function crashed, took too long or couldn't start. `integrationError` says which one |

**Changes**, in the log group `/aws/lambda/evergreen-production-processor`:

```text
filter seconds > 60 or message = "Could not apply an event"
| sort @timestamp
| display @timestamp, event_id, event_type, tries, seconds, exception_name
```

When `exception_name` has an error of Stripe or AWS, the events are tried again and end up in [the dead-letter queue](dead-letter-queue.md) after three tries. When there are only high `seconds`, too many events of one customer waited behind each other, or the processor didn't run for a while.

**Access checks**, in the log group `/aws/vendedlogs/apigateway/evergreen-production-http`:

```text
filter route = "GET /v1/access/{feature}" and (status >= 500 or status = 429 or latency >= 200)
| stats count() as checks, median(latency) as usual, max(latency) as slowest by status, bin(5m)
```

A slow answer is often the first one of a function that wasn't running. This counts them in `/aws/lambda/evergreen-production-api`:

```text
filter @type = "REPORT"
| stats count() as runs, count(@initDuration) as first_runs, max(@initDuration) as slowest_start by bin(1h)
```

## 3. After the fix

The fast alarm turns off up to an hour after the last error, and the slow one up to a day after it. The errors stay in the numbers of the last 30 days.

## When an alarm says INSUFFICIENT_DATA

Nothing was measured for 24 hours. The canary creates all three numbers every 15 minutes, so [look at it](canary.md) first. When it runs, the lines in the log don't fit the patterns anymore. This tries a pattern on a line without changing anything:

```sh
aws logs test-metric-filter --filter-pattern '{ $.message = "Handled an event" && $.seconds <= 60 }' \
  --log-event-messages '<a line from the log>'
```

The patterns are in `infrastructure/modules/evergreen/objectives.tf`.
