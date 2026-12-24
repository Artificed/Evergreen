mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{}"
    }
  }

  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/mock"
    }
  }
}

variables {
  account_id   = "123456789012"
  name         = "evergreen-test-rollout"
  boundary     = "evergreen-boundary-test"
  functions    = { api = "evergreen-test-api", webhook = "evergreen-test-webhook" }
  release      = "abc123"
  step_by_step = true
  namespace    = "Evergreen/test"
  runbook_url  = "https://example.com/runbook"
}

run "a_release_starts_with_a_tenth_of_the_traffic" {
  command = apply

  assert {
    condition     = { for group, settings in aws_codedeploy_deployment_group.function : group => settings.deployment_config_name } == { for group in ["api", "webhook"] : group => "CodeDeployDefault.LambdaCanary10Percent5Minutes" }
    error_message = "Every function has to shift its traffic step by step."
  }

  assert {
    condition = alltrue([
      for group in aws_codedeploy_deployment_group.function :
      one(group.deployment_style).deployment_option == "WITH_TRAFFIC_CONTROL" && one(group.deployment_style).deployment_type == "BLUE_GREEN"
    ])
    error_message = "CodeDeploy accepts nothing else for Lambda."
  }
}

run "one_error_brings_every_function_back" {
  command = apply

  assert {
    condition = alltrue([
      for group in aws_codedeploy_deployment_group.function : one(group.alarm_configuration).enabled &&
      one(group.alarm_configuration).alarms == toset([one(aws_cloudwatch_metric_alarm.errors).alarm_name]) &&
      one(group.auto_rollback_configuration).enabled &&
      contains(one(group.auto_rollback_configuration).events, "DEPLOYMENT_STOP_ON_ALARM")
    ])
    error_message = "All functions have to watch the same alarm, so that they go back together."
  }

  assert {
    condition = alltrue([
      for alarm in aws_cloudwatch_metric_alarm.errors :
      alarm.threshold == 0 && alarm.comparison_operator == "GreaterThanThreshold" && alarm.period == 60 && alarm.treat_missing_data == "notBreaching"
    ])
    error_message = "One error is enough, and no news is good news."
  }
}

run "only_the_errors_of_the_new_release_count" {
  command = apply

  assert {
    condition     = one(aws_cloudwatch_metric_alarm.errors).dimensions == tomap({ release = "abc123" })
    error_message = "The errors of the old release can't stop the one that fixes them."
  }

  assert {
    condition = { for group, filter in aws_cloudwatch_log_metric_filter.errors : filter.log_group_name => filter.pattern } == {
      "/aws/lambda/evergreen-test-api"     = "{ $.level = \"ERROR\" }"
      "/aws/lambda/evergreen-test-webhook" = "{ $.level = \"ERROR\" }"
    }
    error_message = "The errors of every function have to be counted."
  }

  assert {
    condition = alltrue([
      for filter in aws_cloudwatch_log_metric_filter.errors :
      one(filter.metric_transformation).dimensions == tomap({ release = "$.release" }) &&
      one(filter.metric_transformation).namespace == one(aws_cloudwatch_metric_alarm.errors).namespace &&
      one(filter.metric_transformation).name == one(aws_cloudwatch_metric_alarm.errors).metric_name
    ])
    error_message = "The alarm has to watch the metric that the filters write."
  }
}

run "a_preview_gets_a_release_at_once" {
  command = apply

  variables {
    step_by_step = false
  }

  assert {
    condition     = alltrue([for group in aws_codedeploy_deployment_group.function : group.deployment_config_name == "CodeDeployDefault.LambdaAllAtOnce" && length(group.alarm_configuration) == 0])
    error_message = "Nobody uses a preview while it changes."
  }

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.errors) + length(aws_cloudwatch_log_metric_filter.errors) == 0 && output.alarm == null
    error_message = "A preview has no alarms."
  }
}

run "the_role_can_only_shift_traffic" {
  command = apply

  assert {
    condition = {
      for statement in data.aws_iam_policy_document.permissions.statement : statement.sid => [sort(statement.actions), sort(statement.resources)]
      } == {
      ShiftTraffic = [
        tolist(["lambda:GetAlias", "lambda:GetProvisionedConcurrencyConfig", "lambda:UpdateAlias"]),
        tolist([
          "arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-api",
          "arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-api:*",
          "arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-webhook",
          "arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-webhook:*",
        ]),
      ]
      WatchTheAlarm = [
        tolist(["cloudwatch:DescribeAlarms"]),
        tolist(["arn:aws:cloudwatch:us-east-1:123456789012:alarm:evergreen-test-rollout"]),
      ]
    }
    error_message = "CodeDeploy needs nothing else."
  }

  assert {
    condition     = aws_iam_role.this.permissions_boundary == "arn:aws:iam::123456789012:policy/evergreen-boundary-test"
    error_message = "Every role needs the permissions boundary."
  }
}

run "only_these_rollouts_can_use_the_role" {
  command = apply

  assert {
    condition = toset([
      for condition in data.aws_iam_policy_document.trust.statement[0].condition :
      "${condition.test} ${condition.variable} ${one(condition.values)}"
      ]) == toset([
      "StringEquals aws:SourceAccount 123456789012",
      "ArnLike aws:SourceArn arn:aws:codedeploy:us-east-1:123456789012:deploymentgroup:evergreen-test-rollout/*",
    ])
    error_message = "Another application or account can't borrow the role."
  }
}

run "permissions_are_known_before_they_are_applied" {
  command = plan

  assert {
    condition     = aws_iam_role_policy.this.policy != ""
    error_message = "A plan has to show the policy in full, so its ARNs can't come from new resources."
  }
}
