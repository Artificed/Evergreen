# Old demo accounts were not deleted

The alarm `evergreen-<environment>-cleanup` goes off when the nightly cleanup failed three times in a row. Nobody can use these accounts anymore, because the API closes an account after 24 hours. What stays is the test clock at Stripe or the user in Cognito, and the next night tries to delete it again.

## 1. Find out why

Open CloudWatch Logs Insights, pick the log group `/aws/lambda/evergreen-staging-cleanup` and search for errors:

```text
filter level = "ERROR"
| sort @timestamp
```

`kind` is `clocks` for Stripe and `guests` for Cognito, and `exception_name` has the error:

| Error | What it means |
| --- | --- |
| `StripeFailedError` | Stripe didn't answer or refused the request. `exception` shows the type of error, the HTTP status and Stripe's request ID. A 401 means that the key doesn't work anymore, and a 403 that it misses a permission |
| `StripeBusyError` | Stripe got too many requests at that moment, or the test clock was still moving |
| `ClientError` | Cognito refused the request, and `exception` shows why |

The logs never have the name of an account. Stripe's request ID leads to the clock in the logs of the Stripe Dashboard, and this lists the users that are still there:

```sh
name=evergreen-staging-users
pool=$(aws cognito-idp list-user-pools --max-results 60 --query "UserPools[?Name=='$name'].Id" --output text)
aws cognito-idp list-users --user-pool-id "$pool" --filter 'username ^= "demo-"' \
  --query 'Users[].[Username, UserCreateDate]' --output text
```

## 2. Run it again

Fix the cause first, and then start the cleanup by hand:

```sh
aws lambda invoke --function-name evergreen-staging-cleanup:live --cli-read-timeout 310 answer.json
```

Every old account is gone when the output has no `FunctionError`. The alarm turns off by itself after an hour without errors.
