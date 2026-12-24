# An account was different from Stripe

The alarm `evergreen-<environment>-reconciler` went off. The nightly comparison found an account that was different from Stripe, or one that it couldn't compare. A difference is already corrected by then, but it means that an event was missed or handled wrongly, or that somebody deleted a row. When the alarm says `INSUFFICIENT_DATA`, the comparison didn't run at all.

## 1. See what was different

This shows the result of the last night:

```sh
aws dynamodb query --table-name evergreen-staging-app --no-scan-index-forward --max-items 1 \
  --key-condition-expression 'pk = :pk' \
  --expression-attribute-values '{":pk": {"S": "RECONCILIATION"}}'
```

`differences` has the accounts with what was different:

| It lists | What was wrong |
| --- | --- |
| `subscription.` with a field, `entitled` or `clock` | What was saved about the plan, the features or the test clock was out of date |
| `invoice in_...` | This invoice was out of date or missing |
| `profile`, `subscription`, `access` or `lookup ...` | This row was missing. Evergreen never deletes one of them, only DynamoDB does after the account has ended |

`failed` has the accounts that couldn't be compared. This shows the reason:

```sh
aws logs filter-log-events --log-group-name /aws/lambda/evergreen-staging-reconciler \
  --start-time $((($(date +%s) - 86400) * 1000)) --filter-pattern '{ $.level = "WARNING" }' \
  --query 'events[].message' --output text
```

When there is no result, the comparison failed or didn't start. The same command with `ERROR` shows a failure, and this shows whether its schedule is still `ENABLED`:

```sh
aws scheduler get-schedule --group-name evergreen-staging-reconciler --name evergreen-staging-reconciler
```

## 2. Find the event

The page of the account at `/operator/customers/<account ID>` has the timeline, with the correction as its newest entry. [Stripe's list of events](https://dashboard.stripe.com/test/workbench/events) shows what Stripe sent, and it can be filtered by the ID of the Stripe customer, which is on the page of the account. Then look for the event that is missing in the timeline:

- When Stripe couldn't deliver it, **Event deliveries** on the page of the endpoint shows it as failed, with the answer that Stripe got.
- When it arrived but failed, it's on the operator page and in [the dead-letter queue](dead-letter-queue.md).
- When it's in the timeline right after the correction, it was only late. An event that failed twice waits for three minutes, and the comparison only waits for 90 seconds before it corrects an account.
- When it's in the timeline before the correction and the account was still different, the rules are wrong for this case. A new history in `backend/tests/test_any_order.py` with the same events should show it.

Differences in many accounts at once point to a problem with the endpoint or [a bad release](bad-release.md).

## 3. Compare again

Fix the cause first, and then start the comparison by hand:

```sh
aws lambda invoke --function-name evergreen-staging-reconciler:live --cli-read-timeout 610 answer.json
```

Everything is the same again when `differences` and `failed` in `answer.json` are empty. The alarm looks at the last 24 hours, so it turns off by itself a day after the difference was found.
