locals {
  failures     = "${local.name}-failures"
  failures_arn = "arn:aws:sqs:us-east-1:${var.account_id}:${local.failures}"
}

resource "aws_sqs_queue" "failures" {
  name                      = local.failures
  message_retention_seconds = 14 * 24 * 60 * 60
  kms_master_key_id         = data.aws_kms_key.data.arn
  redrive_allow_policy      = jsonencode({ redrivePermission = "denyAll" })
}

data "aws_iam_policy_document" "failures" {
  statement {
    sid       = "OnlyRulesOfThisEnvironment"
    actions   = ["sqs:SendMessage"]
    resources = [local.failures_arn]

    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = concat(values(module.listener)[*].rule_arn, [local.failed_workflows_rule_arn])
    }
  }
}

resource "aws_sqs_queue_policy" "failures" {
  queue_url = aws_sqs_queue.failures.id
  policy    = data.aws_iam_policy_document.failures.json
}

data "aws_iam_policy_document" "keep_failures" {
  statement {
    sid       = "KeepWhatFailed"
    actions   = ["sqs:SendMessage"]
    resources = [local.failures_arn]
  }

  statement {
    sid       = "EncryptWhatFailed"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["sqs.us-east-1.amazonaws.com"]
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "failures" {
  count = local.is_preview ? 0 : 1

  alarm_name          = local.failures
  alarm_description   = "An email, a payment with a new card, a refund or a step of a late payment failed for good. Runbook: ${local.runbooks}/failures.md"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  statistic           = "Maximum"
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  period              = 60
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_topic_arns
  ok_actions          = local.alarm_topic_arns

  dimensions = {
    QueueName = aws_sqs_queue.failures.name
  }
}
