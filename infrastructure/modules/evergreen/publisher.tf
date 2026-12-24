locals {
  bus             = "${local.name}-billing"
  bus_arn         = "arn:aws:events:us-east-1:${var.account_id}:event-bus/${local.bus}"
  unpublished     = "${local.name}-unpublished"
  unpublished_arn = "arn:aws:sqs:us-east-1:${var.account_id}:${local.unpublished}"
}

resource "aws_cloudwatch_event_bus" "billing" {
  name        = local.bus
  description = "Tells the rest of the system what changed for a customer."
}

resource "aws_sqs_queue" "unpublished" {
  name                      = local.unpublished
  message_retention_seconds = 14 * 24 * 60 * 60
  kms_master_key_id         = data.aws_kms_key.data.arn
  redrive_allow_policy      = jsonencode({ redrivePermission = "denyAll" })
}

resource "aws_cloudwatch_metric_alarm" "unpublished" {
  count = local.is_preview ? 0 : 1

  alarm_name          = local.unpublished
  alarm_description   = "A message could not be published for an hour. Runbook: ${local.runbooks}/unpublished-messages.md"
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
    QueueName = aws_sqs_queue.unpublished.name
  }
}

data "aws_iam_policy_document" "publisher" {
  statement {
    sid       = "ReadTheStream"
    actions   = ["dynamodb:DescribeStream", "dynamodb:GetRecords", "dynamodb:GetShardIterator"]
    resources = ["${module.table.arn}/stream/*"]
  }

  statement {
    sid       = "ListingStreamsOnlyAcceptsAllResources"
    actions   = ["dynamodb:ListStreams"]
    resources = ["*"]
  }

  statement {
    sid       = "OpenTheTable"
    actions   = ["kms:Decrypt"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["dynamodb.us-east-1.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:aws:dynamodb:tableName"
      values   = ["${local.name}-app"]
    }
  }

  statement {
    sid       = "PublishOnlyBillingEvents"
    actions   = ["events:PutEvents"]
    resources = [local.bus_arn]

    dynamic "condition" {
      for_each = {
        "events:detail-type" = "Billing event applied"
        "events:source"      = "evergreen.billing"
      }

      content {
        test     = "ForAllValues:StringEquals"
        variable = condition.key
        values   = [condition.value]
      }
    }

    dynamic "condition" {
      for_each = toset(["events:detail-type", "events:source"])

      content {
        test     = "Null"
        variable = condition.key
        values   = ["false"]
      }
    }
  }

  statement {
    sid       = "KeepWhatCouldNotBePublished"
    actions   = ["sqs:SendMessage"]
    resources = [local.unpublished_arn]
  }

  statement {
    sid       = "EncryptWhatCouldNotBePublished"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["sqs.us-east-1.amazonaws.com"]
    }
  }
}

module "publisher" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-publisher"
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.publisher.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.publisher.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 1024
  timeout_seconds    = 30
  log_retention_days = var.log_retention_days

  environment_variables = {
    EVENT_BUS_NAME          = aws_cloudwatch_event_bus.billing.name
    POWERTOOLS_SERVICE_NAME = "publisher"
  }
}

resource "aws_lambda_event_source_mapping" "messages" {
  event_source_arn               = module.table.stream_arn
  function_name                  = module.publisher.name
  starting_position              = "TRIM_HORIZON"
  batch_size                     = 10
  bisect_batch_on_function_error = true
  maximum_record_age_in_seconds  = 3600
  function_response_types        = ["ReportBatchItemFailures"]

  filter_criteria {
    filter {
      pattern = jsonencode({ dynamodb = { NewImage = { pk = { S = [{ prefix = "OUTBOX#" }] } } } })
    }
  }

  destination_config {
    on_failure {
      destination_arn = aws_sqs_queue.unpublished.arn
    }
  }
}
