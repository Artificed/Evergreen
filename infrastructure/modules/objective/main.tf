locals {
  counted = {
    good = { pattern = var.good, value = "1" }
    bad  = { pattern = var.bad, value = "0" }
  }

  speeds = {
    fast = {
      hours = 1
      times = 14.4
      text  = "With as many errors as in the last hour, the errors that 30 days allow are used up in 2 days."
    }
    slow = {
      hours = 24
      times = 3
      text  = "With as many errors as in the last 24 hours, the errors that 30 days allow are used up in 10 days. Without data, nothing was measured for 24 hours."
    }
  }

  fewest_errors = 3
  error_budget  = format("%.5f", 1 - var.goal)
  speed         = "IF((total - good) >= ${local.fewest_errors}, (total - good) / total / ${local.error_budget}, 0)"
}

resource "aws_cloudwatch_log_metric_filter" "events" {
  for_each = local.counted

  name           = "${var.metric}-${each.key}"
  log_group_name = var.log_group_name
  pattern        = each.value.pattern

  metric_transformation {
    namespace = var.namespace
    name      = var.metric
    value     = each.value.value
  }
}

resource "aws_cloudwatch_metric_alarm" "budget" {
  for_each = var.alarms ? local.speeds : {}

  alarm_name                = "${var.name}-${each.key}"
  alarm_description         = "${var.promise}. ${each.value.text} Runbook: ${var.runbook_url}"
  comparison_operator       = "GreaterThanThreshold"
  threshold                 = each.value.times
  evaluation_periods        = 1
  treat_missing_data        = "missing"
  alarm_actions             = var.alarm_topic_arns
  insufficient_data_actions = each.key == "slow" ? var.alarm_topic_arns : []

  metric_query {
    id          = "speed"
    label       = "Times too fast"
    expression  = local.speed
    return_data = true
  }

  dynamic "metric_query" {
    for_each = { total = "SampleCount", good = "Sum" }

    content {
      id = metric_query.key

      metric {
        namespace   = var.namespace
        metric_name = var.metric
        stat        = metric_query.value
        period      = each.value.hours * 60 * 60
      }
    }
  }
}
