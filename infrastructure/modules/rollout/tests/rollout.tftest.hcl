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

run "an_alarm_rolls_back_every_function" {
  command = apply

  assert {
    condition = alltrue([
      for group in aws_codedeploy_deployment_group.function : one(group.alarm_configuration).enabled &&
      one(group.alarm_configuration).alarms == toset([one(aws_cloudwatch_metric_alarm.errors).alarm_name]) &&
      one(group.auto_rollback_configuration).enabled &&
      contains(one(group.auto_rollback_configuration).events, "DEPLOYMENT_STOP_ON_ALARM")
    ])
    error_message = "Every deployment group has to watch the alarm and roll back when it goes off."
  }

  assert {
    condition = alltrue([
      for alarm in aws_cloudwatch_metric_alarm.errors :
      alarm.threshold == 0 && alarm.comparison_operator == "GreaterThanThreshold" && alarm.period == 60 && alarm.treat_missing_data == "notBreaching"
    ])
    error_message = "The alarm has to go off after one error and stay off without data."
  }
}

run "only_the_errors_of_the_new_release_count" {
  command = apply

  assert {
    condition     = one(aws_cloudwatch_metric_alarm.errors).dimensions == tomap({ release = "abc123" })
    error_message = "The alarm can only count the errors of the new release."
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

run "previews_have_no_alarm" {
  command = apply

  variables {
    step_by_step = false
  }

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.errors) + length(aws_cloudwatch_log_metric_filter.errors) == 0 && output.alarm == null
    error_message = "A preview can't have an alarm or a metric."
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
      CodeDeployAsksForEveryAlarm = [
        tolist(["cloudwatch:DescribeAlarms"]),
        tolist(["arn:aws:cloudwatch:us-east-1:123456789012:alarm:*"]),
      ]
    }
    error_message = "CodeDeploy can only shift traffic and read alarms."
  }

  assert {
    condition     = aws_iam_role.this.permissions_boundary == "arn:aws:iam::123456789012:policy/evergreen-boundary-test"
    error_message = "Every role needs the permissions boundary."
  }
}

run "only_this_application_can_use_the_role" {
  command = apply

  assert {
    condition = toset([
      for condition in data.aws_iam_policy_document.trust.statement[0].condition :
      "${condition.test} ${condition.variable} ${one(condition.values)}"
      ]) == toset([
      "StringEquals aws:SourceAccount 123456789012",
      "ArnLike aws:SourceArn arn:aws:codedeploy:us-east-1:123456789012:deploymentgroup:evergreen-test-rollout/*",
    ])
    error_message = "Only deployment groups of this application can use the role."
  }
}

run "the_policy_is_known_in_the_plan" {
  command = plan

  assert {
    condition     = aws_iam_role_policy.this.policy != ""
    error_message = "The plan has to show the whole policy, so its ARNs can't come from new resources."
  }
}
