locals {
  alert_topic_arns = { for group in local.groups_here : group => "arn:aws:sns:${local.regional}:evergreen-alerts-${group}" }
}

resource "aws_sns_topic" "alerts" {
  for_each = local.groups_here

  name              = "evergreen-alerts-${each.key}"
  kms_master_key_id = aws_kms_key.data[each.key].arn
}

data "aws_iam_policy_document" "alerts" {
  for_each = local.groups_here

  statement {
    sid       = "PublishAlerts"
    actions   = ["sns:Publish"]
    resources = [local.alert_topic_arns[each.key]]

    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [var.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = local.alarm_arns[each.key]
    }
  }
}

resource "aws_sns_topic_policy" "alerts" {
  for_each = local.groups_here

  arn    = aws_sns_topic.alerts[each.key].arn
  policy = data.aws_iam_policy_document.alerts[each.key].json
}

resource "aws_sns_topic_subscription" "alerts" {
  for_each = nonsensitive(var.alert_email != null) ? local.groups_here : []

  topic_arn = aws_sns_topic.alerts[each.key].arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_budgets_budget" "monthly" {
  name         = "evergreen-monthly"
  budget_type  = "COST"
  time_unit    = "MONTHLY"
  limit_amount = tostring(var.monthly_budget)
  limit_unit   = "USD"

  dynamic "notification" {
    for_each = toset(["ACTUAL", "FORECASTED"])

    content {
      notification_type          = notification.value
      comparison_operator        = "GREATER_THAN"
      threshold                  = 100
      threshold_type             = "PERCENTAGE"
      subscriber_email_addresses = [var.budget_email]
    }
  }
}
