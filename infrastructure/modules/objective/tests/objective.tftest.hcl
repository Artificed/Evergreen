mock_provider "aws" {}

variables {
  name             = "evergreen-test-webhooks"
  promise          = "99.9% of the valid webhooks get a 200"
  goal             = 0.999
  namespace        = "Evergreen/test"
  metric           = "WebhooksAnswered"
  log_group_name   = "/aws/vendedlogs/apigateway/evergreen-test-http"
  good             = "{ $.status = \"200\" }"
  bad              = "{ $.status != \"200\" }"
  alarms           = true
  alarm_topic_arns = ["arn:aws:sns:us-east-1:123456789012:alerts"]
  runbook_url      = "https://example.com/runbook.md"
}

run "the_average_is_the_share_of_good_events" {
  command = apply

  assert {
    condition = {
      for filter in aws_cloudwatch_log_metric_filter.events : filter.pattern => one(filter.metric_transformation).value
    } == { "{ $.status = \"200\" }" = "1", "{ $.status != \"200\" }" = "0" }
    error_message = "A good event has to count as 1 and a bad one as 0."
  }

  assert {
    condition = alltrue([
      for filter in aws_cloudwatch_log_metric_filter.events :
      filter.log_group_name == var.log_group_name &&
      one(filter.metric_transformation).namespace == "Evergreen/test" &&
      one(filter.metric_transformation).name == "WebhooksAnswered" &&
      one(filter.metric_transformation).default_value == null
    ])
    error_message = "Both have to count in the same metric, and a minute without events can't count as a bad one."
  }
}

run "a_fast_and_a_slow_alarm_watch_the_budget" {
  command = apply

  assert {
    condition = {
      for speed, alarm in aws_cloudwatch_metric_alarm.budget : alarm.alarm_name => [
        alarm.threshold,
        one([for query in alarm.metric_query : one(query.metric).period if query.id == "total"]),
        one([for query in alarm.metric_query : one(query.metric).period if query.id == "good"]),
      ]
      } == {
      evergreen-test-webhooks-fast = [14.4, 3600, 3600]
      evergreen-test-webhooks-slow = [3, 86400, 86400]
    }
    error_message = "The fast alarm looks at an hour and the slow one at a day."
  }

  assert {
    condition = alltrue([
      for alarm in aws_cloudwatch_metric_alarm.budget :
      one([for query in alarm.metric_query : query.expression if query.return_data == true]) == "IF((total - good) >= 3, (total - good) / total / 0.00100, 0)"
    ])
    error_message = "One or two errors alone can't set off an alarm, and 99.9% leaves a budget of 0.1%."
  }

  assert {
    condition     = alltrue([for alarm in aws_cloudwatch_metric_alarm.budget : alarm.alarm_actions == toset(var.alarm_topic_arns)])
    error_message = "Every alarm has to send an alert."
  }

  assert {
    condition     = { for speed, alarm in aws_cloudwatch_metric_alarm.budget : speed => length(alarm.insufficient_data_actions) } == { fast = 0, slow = 1 }
    error_message = "One alert is enough when nothing was measured for a day."
  }

  assert {
    condition = alltrue([
      for alarm in aws_cloudwatch_metric_alarm.budget :
      startswith(alarm.alarm_description, "99.9% of the valid webhooks get a 200. ") && endswith(alarm.alarm_description, "Runbook: https://example.com/runbook.md")
    ])
    error_message = "An alert has to say what was promised and what to do."
  }
}

run "an_objective_can_be_measured_without_alarms" {
  command = apply

  variables {
    alarms = false
  }

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.budget) == 0 && length(output.alarms) == 0
    error_message = "There can't be an alarm when nobody wants to be told."
  }

  assert {
    condition     = length(aws_cloudwatch_log_metric_filter.events) == 2
    error_message = "It still has to be measured."
  }
}

run "nothing_can_promise_a_hundred_percent" {
  command = plan

  variables {
    goal = 1
  }

  expect_failures = [var.goal]
}
