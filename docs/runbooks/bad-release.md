# A release went back

The step "Shift the traffic to this release" failed in the pipeline. The canary failed or the new release logged an error, which sets off the alarm `evergreen-<environment>-rollout`, and every function runs the old release again. The page wasn't changed yet. Nobody has to hurry, but the environment stays on the old release until the next one works.

## 1. Find the error

The log of the failed step shows what stopped the release. When it says that the release doesn't start, the function's name and its error are in the next lines, and no customer ever reached it. When it says that the canary failed, the text after it names the step that didn't work, and [its runbook](canary.md) explains each of them.

For everything else, open CloudWatch Logs Insights, pick all log groups that start with `/aws/lambda/evergreen-staging-`, and search for the errors of the new release:

```text
filter level = "ERROR" and release = "<commit of the new release>"
| sort @timestamp
| display @timestamp, service, message, exception_name, exception
```

## 2. Fix it

| What was wrong | What to do |
| --- | --- |
| The new code or one of its settings | Merge a fix. The next release starts from the old one again |
| Something else at the same moment, like Stripe or AWS | Pick "Re-run failed jobs" in GitHub. It starts the same release again |
| Somebody cancelled the pipeline while the traffic was moving | Pick "Re-run failed jobs" too. CodeDeploy goes on without the pipeline, and the new run waits until it's done |

The tables, queues and permissions of the new release are already there, and the old release works with them.

## 3. Go back by hand

CodeDeploy finishes a release that is still moving, even when somebody changes a function by hand. This stops it and brings back the release before:

```sh
environment=staging
application=evergreen-$environment-rollout
for group in $(aws deploy list-deployment-groups --application-name "$application" \
  --query deploymentGroups --output text); do
  for deployment in $(aws deploy list-deployments --application-name "$application" \
    --deployment-group-name "$group" --include-only-statuses Created InProgress \
    --query deployments --output text); do
    aws deploy stop-deployment --deployment-id "$deployment" --auto-rollback-enabled \
      --query status --output text
  done
done
```

An error that only shows up later doesn't bring anything back. The versions of every older release are still there, so this takes a few seconds:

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

When the failed step names functions that still have the new release, the same lines bring them back.

The page stays on the newer release. The next release that works replaces both.
