locals {
  counted = {
    good = { pattern = var.good_pattern, value = "1" }
    bad  = { pattern = var.bad_pattern, value = "0" }
  }

  windows = {
    fast = {
      hours     = 1
      burn_rate = 14.4
      text      = "Burn rate above 14.4 in the last hour, which uses up the 30-day error budget in 2 days."
    }
    slow = {
      hours     = 24
      burn_rate = 3
      text      = "Burn rate above 3 in the last 24 hours, which uses up the 30-day error budget in 10 days, or no data."
    }
  }

  min_errors   = 3
  error_budget = format("%.5f", 1 - var.target)
  burn_rate    = "IF((total - good) >= ${local.min_errors}, (total - good) / total / ${local.error_budget}, 0)"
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
  for_each = var.alarms ? local.windows : {}

  alarm_name                = "${var.name}-${each.key}"
  alarm_description         = "${var.description}. ${each.value.text} Runbook: ${var.runbook_url}"
  comparison_operator       = "GreaterThanThreshold"
  threshold                 = each.value.burn_rate
  evaluation_periods        = 1
  treat_missing_data        = "missing"
  alarm_actions             = var.alarm_topic_arns
  insufficient_data_actions = each.key == "slow" ? var.alarm_topic_arns : []

  metric_query {
    id          = "burn_rate"
    label       = "Burn rate"
    expression  = local.burn_rate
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
