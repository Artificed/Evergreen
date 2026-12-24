# When something goes wrong

Every alert email links to its part of this page, and the first headings are the names of the alarms. The commands are for staging, so write `production` in them when the alert came from the live site.

CloudWatch > Logs Insights > **Queries** has three saved searches for each environment. `One webhook` shows what every function did with an event, `One account` shows everything about one customer, and `Errors` shows what went wrong in any function. The page of a customer at `/operator` has the IDs to search for, and [a table](#what-the-errors-mean) explains the errors.

`canary`, `reconciler` and `cleanup` can be started by hand after a fix. It worked when the answer has no `FunctionError`:

```sh
aws lambda invoke --function-name evergreen-staging-canary:live --cli-read-timeout 610 answer.json
```

An alarm turns off by itself when the problem is gone.

## canary

Visitors most likely can't use the site. A small function tries it every 15 minutes, and three tries in a row have failed. `Errors` shows which step didn't work:

| The error says | What is wrong |
| --- | --- |
| `POST /v1/demo/session answered with` | Nobody can start a demo account. With a 429, the 50 accounts of the day are used up, and it works again after midnight UTC |
| `The session of a new demo account is already over` | Visitors get logged out |
| `POST /webhooks/stripe answered with` | Stripe's events aren't accepted |
| `An event wasn't applied within 60 seconds` | Events wait in the queue, or they fail |
| `Stripe's event about the skipped day wasn't applied` | Stripe's events don't arrive. The page of the endpoint in Stripe's Dashboard shows the answers it got, and `connect_stripe` in [Setup](setup.md#3-stripe) makes a new endpoint |
| `A free account can use something that only paid plans have` | The rules for the access are wrong, so [go back to the release before](#rollout) first |

When there is no error, the function didn't run. This has to say `ENABLED`:

```sh
aws scheduler get-schedule --group-name evergreen-staging-canary --name evergreen-staging-canary --query State
```

## rollout

The new release logged an error or failed the canary's visits while it got its first traffic, so every function runs the old one again. The log of the failed step in GitHub says why, and `Errors` has the details. Merge a fix, or pick "Re-run failed jobs" when the reason was somewhere else, like at Stripe or AWS.

A release that breaks later doesn't go back by itself. The versions of the older ones are still there, so this takes a few seconds. It also helps when the failed step names functions that still have the new release:

```sh
environment=staging
release=<commit of the release to go back to>
for function in $(aws lambda list-functions --output text \
  --query "Functions[?starts_with(FunctionName, 'evergreen-$environment-')].FunctionName"); do
  version=$(aws lambda list-versions-by-function --function-name "$function" --output text \
    --query "Versions[?Environment.Variables.RELEASE=='$release' && Version!='\$LATEST'].Version")
  aws lambda update-alias --function-name "$function" --name live --function-version "$version" \
    --routing-config 'AdditionalVersionWeights={}' --query FunctionVersion --output text
done
```

CodeDeploy finishes a release that is still moving, even when somebody changes a function by hand. Stop its deployments in the console first.

## events-dead-letters

An event has failed five times, or Stripe or AWS was down for 8 hours. The access of its customer can be wrong until their next event. The message waits in the queue for 14 days.

The operator page at `/operator` lists the events that failed, with their errors. Fix the cause and press **Send everything back** there. This does the same without a login:

```sh
queue=$(aws sqs get-queue-url --queue-name evergreen-staging-events-dead-letters.fifo --query QueueUrl --output text)
arn=$(aws sqs get-queue-attributes --queue-url "$queue" --attribute-names QueueArn --query Attributes.QueueArn --output text)
aws sqs start-message-move-task --source-arn "$arn" --destination-arn "${arn/-dead-letters/}"
```

An event is missing on that page when it stopped the whole function every time. The first command under [failures](#failures) shows its ID, with the name of this queue in it, and `One webhook` shows the rest.

## crashes

The function that applies Stripe's events has stopped before it was done, three times within 15 minutes. It ran out of time or memory, or it couldn't start. The events that it was working on come back every 3 minutes and stop it again, so fix the cause soon. This shows the last thing that each of these runs did, in the log group `/aws/lambda/evergreen-staging-processor`:

```text
filter message = "Ran out of time" or ispresent(errorType)
    or (type = "platform.report" and record.status != "success")
| display @timestamp, event_id, errorType, errorMessage, record.status, record.errorType, record.metrics.maxMemoryUsedMB
```

## failures

An email, a refund, the payment with a new card or a step of a late payment has failed for good. The customer's access is right. The message waits for 14 days:

```sh
queue=$(aws sqs get-queue-url --queue-name evergreen-staging-failures --query QueueUrl --output text)
aws sqs receive-message --queue-url "$queue" --max-number-of-messages 10 --visibility-timeout 30 \
  --message-attribute-names All --query 'Messages[].[Body, MessageAttributes]'
```

`functionArn` or `TARGET_ARN` says what failed, and `responsePayload` or `ERROR_MESSAGE` says why. A message with `"source": "aws.states"` is about the workflow of a late payment. `name` is the ID of the invoice there, and `Errors` has the reason.

After a fix, this tries everything in the queue again, and nothing happens twice:

```sh
eval "$(aws configure export-credentials --format env)"
docker compose run --rm script retry_failures staging
```

When Stripe answered with a 500, a refund has to wait for the next full hour, because Stripe repeats its last answer until then.

## unpublished

A message couldn't be sent to the other functions for an hour. The customer's access is right, but emails are missing and late payments aren't followed up. `Errors` has the reason. When it shows nothing, the trigger of `evergreen-staging-publisher` in the Lambda console is off.

After a fix, this sends the messages again. A message that arrives twice changes nothing:

```sh
eval "$(aws configure export-credentials --format env)"
docker compose run --rm script republish_messages staging
```

## reconciler

The nightly comparison found an account that was different from Stripe, or it couldn't compare one. `/operator/health` shows which one and what was different. It's already corrected, but something went wrong before that:

- Stripe couldn't deliver an event. **Event deliveries** on the page of the endpoint in Stripe's Dashboard shows the answer it got.
- An event has failed, so it's on the operator page.
- An event was only late, so it's in the timeline of the account right after the correction.
- An event was handled wrongly. It's in the timeline before the correction, and a new case in `backend/tests/test_any_order.py` with the same events should show it.
- Somebody has deleted a row.

When it couldn't compare an account, the log of `evergreen-staging-reconciler` has the reason as a warning. The alarm looks at the last 24 hours, so it stays on for a day.

## cleanup

The nightly cleanup of old demo accounts has failed three times. Nobody can use these accounts anymore, and the next night tries again. `Errors` has the reason.

## flood

The API has been getting more than 8 requests a second for 15 minutes, which is far more than visitors make. This shows where they go, in the log group `/aws/vendedlogs/apigateway/evergreen-staging-http`:

```text
stats count() as requests by route, status
| sort requests desc
```

The firewall blocks an address that sends more than 2,000 requests within 5 minutes, or more than 500 to the same path. It only sees what comes through the site. Requests to the API's own address get a 403, but they still count. When they don't stop, this turns the API off, also for the site and for Stripe:

```sh
api=$(aws apigatewayv2 get-apis --query "Items[?Name=='evergreen-staging-http'].ApiId" --output text)
aws apigatewayv2 update-api --api-id "$api" --disable-execute-api-endpoint
```

`--no-disable-execute-api-endpoint` turns it on again, and so does the next release. Start `reconciler` by hand after that, because events from Stripe can be missing.

## webhooks, changes and access

Errors use up [what Evergreen promises](../README.md#what-evergreen-promises) too fast. The alarms with `fast` in their name look at the last hour, and the ones with `slow` at the last day.

| Alarm | What the customers notice |
| --- | --- |
| `webhooks` | Stripe can't deliver its events, so the access changes late |
| `changes` | Somebody has paid and can't use the plan yet, or has cancelled and still can |
| `access` | The app waits too long when it asks what a customer can use |

The dashboard `evergreen-production-overview` in CloudWatch shows when it started. When that was with a release, [go back to the one before](#rollout) first. These two searches show what counts as an error, the first one in the log group `/aws/vendedlogs/apigateway/evergreen-production-http` and the second one in `/aws/lambda/evergreen-production-processor`:

```text
filter (route = "POST /webhooks/stripe" and status not in ["200", "400"])
  or (route = "GET /v1/access/{feature}" and (status >= 500 or status = 429 or latency >= 200))
| stats count() as errors, max(latency) as slowest by route, status, bin(5m)
```

```text
filter seconds > 60 or message = "Could not apply an event"
| display @timestamp, event_id, event_type, tries, seconds, exception_name
```

An event counts as late as soon as its third try has failed. With `StripeDownError` for many customers, [Stripe is down](#stripe-is-down) and nothing has to be done.

When the alarm says `INSUFFICIENT_DATA`, nothing was measured for a day. The canary's visits count too, so look at [its alarm](#canary) first.

## assistant

| Alarm | What it means |
| --- | --- |
| `assistant-failures` | 3 questions within an hour got no answer |
| `assistant-budget` | The assistant has used 80% of its money for the day. Nothing is broken, and the next day starts at midnight UTC |
| `questions-dead-letters` | One question has crashed the function three times |

Billing works without the assistant, and a customer without an answer can send the question to a person. This shows how the questions ended, in the log group `/aws/lambda/evergreen-staging-assistant`:

```text
filter message = "Handled a question"
| stats count() as questions by ending, error
```

An `error` like `ServiceUnavailableException` or `ThrottlingException` comes from Amazon Bedrock and goes away by itself. With `AccessDeniedException` or `ResourceNotFoundException`, the function has lost its permission or AWS doesn't offer the model anymore, and [the report](evals.md) shows which other model can take over. `wrong_answer` means that the second try had a mistake too.

This turns the assistant off, for example when it says something wrong. `--enabled` turns it on again, and so does the next release:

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

## What the errors mean

| Error | What it means |
| --- | --- |
| `StripeFailedError` | Stripe refused the request. The text has the status and Stripe's request ID. A 401 means that the key doesn't work anymore, and a 403 that it misses a permission |
| `StripeDownError` | Stripe didn't answer, or only with an error of its own |
| `StripeBusyError` | Stripe got too many requests, or the test clock of the customer was still moving |
| `KeyNotSavedYetError`, `NotASandboxKeyError` | The environment has no Stripe key yet, or a live one. [Setup](setup.md#3-stripe) explains how to save it |
| `UnknownProductError` | The customer has a subscription for a product that isn't one of the plans |
| `OldVersionError` | Other events of this customer were saved at the same moment, several times in a row |
| `OutOfTimeError` | The events before this one took too long, or Stripe was slow |
| `MissingEventError` | The event is in the queue but not in the table |
| `ClientError` | AWS refused a request, and the text says which one |

The same error for many customers points to a bad release, or to a problem at Stripe or AWS.

## Stripe is down

[status.stripe.com](https://status.stripe.com) shows it. Customers keep the access they have, and the page still shows their plan, invoices and timeline. Nobody can start a demo account or change a plan. Stripe's events are tried again for 8 hours, and the last ones are applied within 5 minutes after Stripe is back.

When it took longer than that:

1. Press **Send everything back** on the operator page.
2. Start `reconciler` by hand, which corrects every account that is still different.

A refund or a payment with a new card is only tried for a few minutes, so look at [the failures](#failures) in any case.

## A secret has leaked

A secret that was in a commit, a log or a chat has leaked, also when it was deleted right away.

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

Then run the job in GitHub again that deployed the newest release. It turns on what a restored table doesn't have, like its stream and its backups, and it starts the processor again. Start `reconciler` by hand after that, and send back [the events that have failed](#events-dead-letters). One that fails again with `MissingEventError` came in during the last seconds before the table was deleted. The backup doesn't have it, and `reconciler` has already corrected its customer, so delete its message.

It also works without a backup. Turn the processor off, run the job and start `reconciler`. The job makes an empty table, and `reconciler` fills it with every customer who has a subscription at Stripe. The timeline, the emails, the questions and the refunds are gone then, and so are the accounts without a subscription.
