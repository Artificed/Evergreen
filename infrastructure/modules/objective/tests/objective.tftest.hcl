mock_provider "aws" {}

variables {
  name             = "evergreen-test-webhooks"
  description      = "99.9% of the valid webhooks get a 200"
  target           = 0.999
  namespace        = "Evergreen/test"
  metric           = "WebhooksAnswered"
  log_group_name   = "/aws/vendedlogs/apigateway/evergreen-test-http"
  good_pattern     = "{ $.status = \"200\" }"
  bad_pattern      = "{ $.status != \"200\" }"
  alarms           = true
  alarm_topic_arns = ["arn:aws:sns:us-east-1:123456789012:alerts"]
  runbook_url      = "https://example.com/runbook.md"
}

run "a_minute_without_events_is_not_counted" {
  command = apply

  assert {
    condition     = alltrue([for filter in aws_cloudwatch_log_metric_filter.events : one(filter.metric_transformation).default_value == null])
    error_message = "The metric can't have a default value, because a minute without events would count as a bad one."
  }
}

run "burn_rate_alarms_send_alerts" {
  command = apply

  assert {
    condition = alltrue([
      for alarm in aws_cloudwatch_metric_alarm.budget :
      one([for query in alarm.metric_query : query.expression if query.return_data == true]) == "IF((total - good) >= 3, (total - good) / total / 0.00100, 0)"
    ])
    error_message = "An alarm needs at least 3 errors, and a target of 99.9% leaves an error budget of 0.1%."
  }

  assert {
    condition     = alltrue([for alarm in aws_cloudwatch_metric_alarm.budget : alarm.alarm_actions == toset(var.alarm_topic_arns)])
    error_message = "Every alarm has to send an alert."
  }

  assert {
    condition = alltrue([
      for alarm in aws_cloudwatch_metric_alarm.budget :
      startswith(alarm.alarm_description, "99.9% of the valid webhooks get a 200. ") && endswith(alarm.alarm_description, "Runbook: https://example.com/runbook.md")
    ])
    error_message = "Every alarm has to start with the objective and end with the link to its runbook."
  }
}

run "an_objective_works_without_alarms" {
  command = apply

  variables {
    alarms = false
  }

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.budget) == 0 && length(output.alarms) == 0
    error_message = "The alarms have to be gone."
  }

  assert {
    condition     = length(aws_cloudwatch_log_metric_filter.events) == 2
    error_message = "The metric has to stay."
  }
}

run "a_target_of_100_percent_is_refused" {
  command = plan

  variables {
    target = 1
  }

  expect_failures = [var.target]
}
