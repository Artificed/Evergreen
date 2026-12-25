# Runbook

Every alarm email links to its section here. The commands are for staging, so write `production` when the alarm came from the live site. They need a login to the AWS account of that environment, with `us-east-1` as the region.

The dashboard `evergreen-staging-overview` in CloudWatch shows all alarms, the queues and the errors of each function. An alarm that's over is gone from `/health` on the site within 15 minutes.

CloudWatch > Logs Insights > **Queries** has three saved searches for each environment: `One webhook` shows what every function did with an event, `One account` shows everything about one customer, and `Errors` shows what went wrong in any function. The operator page has the IDs to search for.

`canary`, `reconciler` and `cleanup` can be started by hand. It worked when the answer has no `FunctionError`:

```sh
aws lambda invoke --function-name evergreen-staging-canary:live --cli-read-timeout 610 answer.json
```

## canary

The canary uses the site like a visitor every 15 minutes, and it has failed three times in a row. `Errors` shows which step didn't work:

| The error says | What is wrong |
| --- | --- |
| `POST /v1/demo/session answered with` | Nobody can start a demo account. A 429 means that [the accounts of the day are used up](#demo-accounts), and a 503 that [Stripe is down](#stripe-is-down). After a 500, the error of `evergreen-staging-api` is in the same list |
| `The session of a new demo account is already over` | Visitors get logged out. When it started with a release, [go back to an older one](#rollout). Otherwise, look for a change in the user pool `evergreen-staging-users` |
| `POST /webhooks/stripe answered with` | Stripe's events aren't accepted. After a 500, the error of `evergreen-staging-webhook` is in the same list |
| `An event wasn't applied within 60 seconds` | Events wait in the queue, or they fail. The dashboard shows how many wait, and the last search under [webhooks, changes and access](#webhooks-changes-and-access) shows why they fail |
| `Stripe's event about the skipped day wasn't applied` | Stripe's events don't arrive. `connect_stripe` in [Setup](setup.md#3-stripe) makes a new endpoint |
| `An event was applied 2 times` | Repeated events aren't recognized anymore, so [go back to an older release](#rollout) |
| `A free account can use something that only paid plans have` | The rules for the access are wrong, so [go back to an older release](#rollout) |

When there's no error, the function didn't run, so check that its schedule `evergreen-staging-canary` in EventBridge Scheduler is enabled.

## rollout

The new release logged an error or failed the canary's visits while it got its first traffic, so all functions are back on the old one. The log of the failed step in GitHub has the reason. Merge a fix, or re-run the failed jobs when the problem was at Stripe or AWS.

A release that breaks later has to be rolled back by hand, with the full commit of an older one from **Actions > Release** in GitHub:

```sh
eval "$(aws configure export-credentials --format env)"
docker compose run --rm tools tools/roll-back.sh staging COMMIT
```

When the release is still moving, stop its deployments in the CodeDeploy console first.

Only the functions go back, with their code and settings. Everything else stays on the new release, like the page, the permissions, the routes and the workflow for late payments. Revert the commit on `main` after that, or the next release brings it back.

A change of a permission, a route or the workflow reaches everybody before the new functions get their first 10% of the traffic, so it has to work with the release before it too.

## events-dead-letters

An event has failed for good. It gets up to 100 tries in about 8 hours when the error passes by itself, like an outage of Stripe or AWS or a busy table. From the fifth try on, any other error ends it. The access of its customer can be wrong until their next event or the nightly comparison.

The operator page lists the failed events with their errors. Fix the cause and press **Send everything back** there. This does the same without a login, within 14 days:

```sh
queue=$(aws sqs get-queue-url --queue-name evergreen-staging-events-dead-letters.fifo --query QueueUrl --output text)
arn=$(aws sqs get-queue-attributes --queue-url "$queue" --attribute-names QueueArn --query Attributes.QueueArn --output text)
aws sqs start-message-move-task --source-arn "$arn" --destination-arn "${arn/-dead-letters/}"
```

An event that stopped the whole function every time isn't on that page. To see its ID, run the commands under [failures](#failures) with `evergreen-staging-events-dead-letters.fifo` as the name of the queue.

## crashes

The processor stopped before it was done, three times within 15 minutes. It ran out of time or memory, or it couldn't start. The events it was working on come back every 3 minutes, so fix the cause soon. This shows the last thing that each of these runs did, in the log group `/aws/lambda/evergreen-staging-processor`:

```text
filter message = "Ran out of time" or ispresent(errorType)
    or (type = "platform.report" and record.status != "success")
| display @timestamp, event_id, errorType, errorMessage, record.status, record.errorType, record.metrics.maxMemoryUsedMB
```

## failures

An email, a refund, the payment with a new card or a step of a late payment has failed for good. The customer's access is right. The queue keeps it for 14 days:

```sh
queue=$(aws sqs get-queue-url --queue-name evergreen-staging-failures --query QueueUrl --output text)
aws sqs receive-message --queue-url "$queue" --max-number-of-messages 10 --visibility-timeout 30 \
  --message-attribute-names All --query 'Messages[].[Body, MessageAttributes]'
```

`functionArn` or `TARGET_ARN` says what failed, and `responsePayload` or `ERROR_MESSAGE` says why. In a message with `"source": "aws.states"`, `name` is the ID of the unpaid invoice.

After a fix, this tries everything in the queue again:

```sh
eval "$(aws configure export-credentials --format env)"
docker compose run --rm script retry_failures staging
```

A refund that got a 500 from Stripe has to wait for the next full hour, because Stripe repeats that answer until then. Everything else can be tried again right away.

## unpublished

A message couldn't be sent to EventBridge for an hour. The customer's access is right, but emails are missing and late payments aren't followed up. `Errors` has the reason. When it shows nothing, the publisher's trigger [was off for a while](#notifier).

After a fix, this sends the messages again:

```sh
eval "$(aws configure export-credentials --format env)"
docker compose run --rm script republish_messages staging
```

## notifier

The notifier hasn't run for an hour, although the canary changes an account every 15 minutes. The customers' access is right, but emails are missing. When the alarm `canary` or `unpublished` is on too, start with that one. Otherwise the publisher's trigger is off, or it can't read the table's stream:

```sh
source=$(aws lambda list-event-source-mappings --function-name evergreen-staging-publisher:live \
  --query 'EventSourceMappings[0].UUID' --output text)
aws lambda get-event-source-mapping --uuid "$source" --query '[State, LastProcessingResult]' --output text
```

With `Enabled`, the text after it says what's wrong. With `Disabled`, this turns it on again, and so does the next release:

```sh
aws lambda update-event-source-mapping --uuid "$source" --enabled
```

The stream keeps messages for 24 hours. The ones that have waited for more than an hour go to the queue of [unpublished](#unpublished) messages when the trigger works again.

When nothing is wrong with the trigger, the rule `evergreen-staging-notifier` on the event bus `evergreen-staging-billing` is off.

## reconciler

The nightly comparison corrected an account that was different from Stripe, it couldn't compare one, or it didn't run. `/health` shows when it ran last, and an operator also sees the accounts there.

When that was more than a day ago, `Errors` has the reason. When there's no error, check that its schedule `evergreen-staging-reconciler` in EventBridge Scheduler is enabled. `One account` shows why an account couldn't be compared, in the line `Could not compare a customer`. Start `reconciler` by hand after that.

These are the usual reasons for a difference:

- Stripe couldn't deliver an event. **Event deliveries** on the page of the endpoint in Stripe's Dashboard shows the answer it got.
- An event has failed, so it's on the operator page.
- An event was late, so it's in the timeline of the account right after the correction.
- An event was handled wrongly. It's in the timeline before the correction. Add a case with the same events to `backend/tests/test_any_order.py`.

The alarm looks at the last 24 hours, so it stays on for a day.

## cleanup

The nightly cleanup of old demo accounts has failed three times. Nobody can use these accounts anymore, and the next night tries again. `Errors` has the reason.

## demo-accounts

The 50 demo accounts of the day are used up, so new visitors can't start one before midnight UTC. This shows how many were refused, in the log group `/aws/lambda/evergreen-production-api`:

```text
filter message = "Answered a request" and route = "/v1/demo/session"
| stats count() as visitors by problem
```

One address gets 10 accounts at most, so they came from several. `DEMOS_A_DAY` in `backend/src/evergreen/domain/demo.py` is the limit.

## server-errors

Three requests within 15 minutes got a server error, so a visitor's click didn't work, or Stripe has to send an event again. This shows the routes, in the log group `/aws/vendedlogs/apigateway/evergreen-staging-http`:

```text
filter status >= 500
| stats count() as errors by route, status, integrationError
```

When `integrationError` isn't `-`, the function gave no answer, and the text says why. Otherwise the function answered with the error itself. `Errors` has the reason for `POST /webhooks/stripe`, and this shows it for all other routes, in the log group `/aws/lambda/evergreen-staging-api`:

```text
filter message = "Could not answer a request"
| display @timestamp, problem, exception_name, exception
```

With `StripeDownError`, [Stripe is down](#stripe-is-down). When the errors started with a release, [go back to an older one](#rollout).

## flood

The API has been getting more than 5 requests a second for 15 minutes. When they go to `POST /v1/demo/session`, nobody else can start a demo account. This shows the routes, in the log group `/aws/vendedlogs/apigateway/evergreen-staging-http`:

```text
stats count() as requests by route, status
| sort requests desc
```

The firewall only sees what comes through the site. Requests to the API's own address get a 403, but they still cost money. When they don't stop, this turns the API off, also for the site and for Stripe:

```sh
api=$(aws apigatewayv2 get-apis --query "Items[?Name=='evergreen-staging-http'].ApiId" --output text)
aws apigatewayv2 update-api --api-id "$api" --disable-execute-api-endpoint
```

`--no-disable-execute-api-endpoint` turns it on again, and so does the next release. Start `reconciler` by hand after that.

## webhooks, changes and access

An error budget is running out. The alarms with `fast` in their name look at the last hour, and the ones with `slow` at the last day.

| Alarm | Goal | What customers notice |
| --- | --- | --- |
| `webhooks` | 99.9% of valid webhooks get a 200 | The access changes late |
| `changes` | 99.5% of events are applied within 60 seconds | Somebody has paid and can't use the plan yet, or has cancelled and still can |
| `access` | 99% of access checks answer within 200 ms | The app is slow when it asks what a customer can use |

The dashboard `evergreen-production-overview` in CloudWatch shows when it started. When that was with a release, [go back to an older one](#rollout). These searches show the errors, the first one in the log group `/aws/vendedlogs/apigateway/evergreen-production-http` and the second one in `/aws/lambda/evergreen-production-processor`:

```text
filter (route = "POST /webhooks/stripe" and status not in ["200", "400"])
  or (route = "GET /v1/access/{feature}" and (status >= 500 or status = 429 or latency >= 200))
| stats count() as errors, max(latency) as slowest by route, status, bin(5m)
```

```text
filter seconds > 60 or message = "Could not apply an event"
| display @timestamp, event_id, event_type, tries, seconds, exception_name
```

With `StripeDownError` for many customers, [Stripe is down](#stripe-is-down). When the alarm says `INSUFFICIENT_DATA`, look at [the canary](#canary) first, because its visits count too.

## assistant

| Alarm | What it means |
| --- | --- |
| `assistant-failures` | 3 questions within an hour got no answer |
| `assistant-budget` | The assistant has used 80% of its money for the day. The next day starts at midnight UTC |
| `questions-dead-letters` | One question has crashed the function three times |

Billing works without the assistant, and customers can send their question to an operator. This shows how the questions ended, in the log group `/aws/lambda/evergreen-staging-assistant`:

```text
filter message = "Handled a question"
| stats count() as questions by ending, error
```

| Error | What it means |
| --- | --- |
| `ReadTimeoutError`, `ServiceUnavailableException`, `ThrottlingException` | Amazon Bedrock is slow or busy, which goes away by itself |
| `AccessDeniedException`, `ResourceNotFoundException` | The function has lost its permission, or AWS doesn't offer the model anymore. [The report](evals.md) shows which other model can take over, and `infrastructure/modules/evergreen/assistant.tf` has the setting |
| `wrong_answer` | The answer didn't pass the check against the account, and the second one didn't either |
| `too_many_calls` | The model had four turns and still no answer to show |
| `out_of_time` | The model needed more than 25 seconds |
| `too_late` | The question waited for more than 30 seconds, or its answer came after a minute |

This turns the assistant off. `--enabled` turns it on again, and so does the next release:

```sh
source=$(aws lambda list-event-source-mappings --function-name evergreen-staging-assistant:live \
  --query 'EventSourceMappings[0].UUID' --output text)
aws lambda update-event-source-mapping --uuid "$source" --no-enabled
```

The questions in the dead-letter queue are too old for an answer. Fix the cause and delete them:

```sh
queue=$(aws sqs get-queue-url --queue-name evergreen-staging-questions-dead-letters.fifo --query QueueUrl --output text)
aws sqs purge-queue --queue-url "$queue"
```

## Stripe is down

[status.stripe.com](https://status.stripe.com) shows it. Customers keep the access they have, but nobody can start a demo account or change a plan. Stripe's events are tried again for 8 hours.

When it took longer than that:

1. Press **Send everything back** on the operator page.
2. Start `reconciler` by hand.

A refund or a payment with a new card is only tried for a few minutes, so look at [the failures](#failures) in any case.

## A secret has leaked

Replace it, also when it was deleted right away from the commit, the log or the chat.

| Secret | How to replace it |
| --- | --- |
| A Stripe key | **Rotate key** on [the page with the keys](https://dashboard.stripe.com/test/apikeys), with **Now** as the end of the old one. Then `save_stripe_key` in [Setup](setup.md#3-stripe), for every environment that uses the key |
| The signing secret of the webhooks | `connect_stripe` in [Setup](setup.md#3-stripe) makes a new one |
| The login of an operator | `create_operator` in [Setup](setup.md#4-an-operator) with `--replace` |
| The secret between CloudFront and the API | Raise `origin_secret_version` for the module in `infrastructure/environments/staging/main.tf`, or add it with a 2, and release it. The Terraform state has the next one too, so do it twice when somebody has read the state |
| The secret for the visitors' addresses | Raise `value_wo_version` of `visitor_secret` in `infrastructure/bootstrap/secrets.tf` and apply it |

There are no permanent AWS keys. **Revoke active sessions** on the page of a role in IAM ends a temporary login right away.

**View request logs** in the menu of a Stripe key shows what it was used for. This shows who has read which secret in AWS:

```sh
aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=GetParameter \
  --max-items 200 --query 'Events[].CloudTrailEvent' --output json \
  | jq -r '.[] | fromjson | [.eventTime, (.userIdentity.arn | split("/") | last), .requestParameters.name] | @tsv'
```

## Rows are missing

Start `reconciler` by hand first. It brings back what Stripe knows, like the plan, the access and the invoices. The timeline, the emails, the questions and the refunds are only in the table, so they come from a copy of it. AWS can make one from any second of the last 35 days:

```sh
aws dynamodb restore-table-to-point-in-time --source-table-name evergreen-staging-app \
  --target-table-name evergreen-staging-app-restored --restore-date-time 2026-12-24T03:00:00Z
aws dynamodb wait table-exists --table-name evergreen-staging-app-restored

eval "$(aws configure export-credentials --format env)"
docker compose run --rm script restore_rows staging evergreen-staging-app-restored
```

The last command counts the rows that only the copy has, and with `--write` at the end it brings them back. It never changes a row that is still there. Start `reconciler` once more after that, because the copy is older than what Stripe has now, and delete the copy:

```sh
aws dynamodb delete-table --table-name evergreen-staging-app-restored
```

## The whole table is gone

AWS keeps a deleted table for 35 days. Turn the processor off so that the events wait in the queue, and bring the table back:

```sh
source=$(aws lambda list-event-source-mappings --function-name evergreen-staging-processor:live \
  --query 'EventSourceMappings[0].UUID' --output text)
aws lambda update-event-source-mapping --uuid "$source" --no-enabled

backup=$(aws dynamodb list-backups --table-name evergreen-staging-app --backup-type SYSTEM \
  --query 'sort_by(BackupSummaries, &BackupCreationDateTime)[-1].BackupArn' --output text)
aws dynamodb restore-table-from-backup --target-table-name evergreen-staging-app --backup-arn "$backup"
aws dynamodb wait table-exists --table-name evergreen-staging-app
aws dynamodb update-table --table-name evergreen-staging-app --deletion-protection-enabled
```

Then start **Actions > Release > Run workflow** on `main` in GitHub. The release turns on what a restored table doesn't have, like its stream and its backups, and it starts the processor again. Start `reconciler` by hand after that, and send back [the events that have failed](#events-dead-letters). One that fails again with `MissingEventError` came in during the last seconds before the table was deleted. The backup doesn't have it, and `reconciler` has already corrected its customer, so delete its message.

It also works without a backup. Turn the processor off, start the release and then `reconciler`. The release makes an empty table, and `reconciler` fills it with every customer who has a subscription at Stripe. The timeline, the emails, the questions and the refunds are gone then, and so are the accounts without a subscription.
