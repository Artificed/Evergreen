# The canary failed

The alarm `evergreen-<environment>-canary` went off. The canary is a function that uses the site like a visitor every 15 minutes. Three runs in a row failed, so visitors most likely have the same problem right now. When the alarm says `INSUFFICIENT_DATA`, the canary didn't run at all.

## 1. Find the step that failed

This shows the errors of the last hour:

```sh
aws logs filter-log-events --log-group-name /aws/lambda/evergreen-staging-canary \
  --start-time $((($(date +%s) - 3600) * 1000)) --filter-pattern '{ $.level = "ERROR" }' \
  --query 'events[].message' --output text
```

| The error says | What is wrong |
| --- | --- |
| `POST /v1/demo/session answered with` | Nobody can start a demo account. The text after it has a `request_id` to search for in the logs of the API. With a 429, the 50 accounts of the day are gone and the canary has lost its own, so it works again after midnight UTC |
| `The session of a new demo account is already over` | Visitors get logged out, so look for `POST /v1/session/refresh` in the logs of the API |
| `POST /webhooks/stripe answered with` | Stripe's events aren't accepted. The logs of the webhook function have the reason |
| `An event wasn't applied within 60 seconds` | Events wait in the queue. The logs of the processor have the reason, and after three tries they are in [the dead-letter queue](dead-letter-queue.md) |
| `Stripe's event about the skipped day wasn't applied` | Our own test event works, but Stripe's events don't arrive. The page of the endpoint in Stripe's Dashboard shows the answers it got, and `connect-stripe` in [Setup](../setup.md) makes a new endpoint |
| `A free account can use something that only paid plans have` | The rules for the access are wrong. Go back to [an older release](bad-release.md) first and look for the reason after that |

When it didn't run at all, look at its schedule. The state has to be `ENABLED`:

```sh
aws scheduler get-schedule --group-name evergreen-staging-canary --name evergreen-staging-canary
```

## 2. Try it again

Fix the cause first, and then start the canary by hand:

```sh
aws lambda invoke --function-name evergreen-staging-canary:live --cli-read-timeout 200 answer.json
```

Everything works again when the output has no `FunctionError`. The alarm turns off by itself 15 minutes after the last error.
