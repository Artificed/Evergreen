locals {
  processor_timeout_seconds = 30

  processor_key     = "/evergreen/${var.environment_type}/stripe/processor-key"
  processor_key_arn = "arn:aws:ssm:us-east-1:${var.account_id}:parameter${local.processor_key}"
}

data "aws_iam_policy_document" "processor" {
  dynamic "statement" {
    for_each = {
      ReadEventsAndLookups = { action = "dynamodb:GetItem", rows = ["EVENT#*", "STRIPE#*"] }
      ReadCustomers        = { action = "dynamodb:Query", rows = ["CUSTOMER#*"] }
      MarkEvents           = { action = "dynamodb:UpdateItem", rows = ["EVENT#*"] }
    }

    content {
      sid       = statement.key
      actions   = [statement.value.action]
      resources = [module.table.arn]

      condition {
        test     = "ForAllValues:StringLike"
        variable = "dynamodb:LeadingKeys"
        values   = statement.value.rows
      }

      condition {
        test     = "Null"
        variable = "dynamodb:LeadingKeys"
        values   = ["false"]
      }
    }
  }

  dynamic "statement" {
    for_each = {
      SaveChangesOnlyInOneTransaction      = { action = "dynamodb:PutItem", rows = ["CUSTOMER#*", "OUTBOX#*"] }
      CountExperimentsOnlyInOneTransaction = { action = "dynamodb:UpdateItem", rows = ["CUSTOMER#*"] }
    }

    content {
      sid       = statement.key
      actions   = [statement.value.action]
      resources = [module.table.arn]

      condition {
        test     = "ForAnyValue:StringEquals"
        variable = "dynamodb:EnclosingOperation"
        values   = ["TransactWriteItems"]
      }

      condition {
        test     = "ForAllValues:StringLike"
        variable = "dynamodb:LeadingKeys"
        values   = statement.value.rows
      }

      condition {
        test     = "Null"
        variable = "dynamodb:LeadingKeys"
        values   = ["false"]
      }
    }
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
    sid       = "TakeEventsFromTheQueue"
    actions   = ["sqs:ChangeMessageVisibility", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ReceiveMessage"]
    resources = [module.events.arn]
  }

  statement {
    sid       = "PutEventsAsideThatFailForGood"
    actions   = ["sqs:SendMessage"]
    resources = [module.events.dead_letters_arn]
  }

  statement {
    sid       = "OpenAndSealQueuedEvents"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["sqs.us-east-1.amazonaws.com"]
    }
  }

  statement {
    sid       = "ReadTheStripeKey"
    actions   = ["ssm:GetParameter"]
    resources = [local.processor_key_arn]
  }

  statement {
    sid       = "DecryptTheStripeKey"
    actions   = ["kms:Decrypt"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.us-east-1.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:PARAMETER_ARN"
      values   = [local.processor_key_arn]
    }
  }
}

module "processor" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-processor"
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.processor.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.processor.handler.handler"
  layers             = concat([aws_lambda_layer_version.libraries.arn], local.faults_layer)
  memory_mb          = 1024
  timeout_seconds    = local.processor_timeout_seconds
  log_retention_days = var.log_retention_days

  environment_variables = merge(local.stripe_stand_in, local.faults_settings, {
    DEAD_LETTERS_URL        = module.events.dead_letters_url
    MOST_TRIES              = module.events.most_tries
    POWERTOOLS_SERVICE_NAME = "processor"
    QUEUE_URL               = module.events.url
    STRIPE_KEY_PARAMETER    = local.processor_key
    TABLE_NAME              = module.table.name
  })
}

resource "aws_lambda_event_source_mapping" "events" {
  event_source_arn        = module.events.arn
  function_name           = module.processor.arn
  batch_size              = 5
  function_response_types = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = try(var.drill.processors, 2)
  }

  depends_on = [module.events]
}

resource "aws_cloudwatch_metric_alarm" "crashes" {
  count = local.is_preview ? 0 : 1

  alarm_name          = "${local.name}-crashes"
  alarm_description   = "The function that applies Stripe's events stopped before it was done, three times within 15 minutes. Runbook: ${local.alerts}#crashes"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 3
  period              = 900
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_topic_arns
  ok_actions          = local.alarm_topic_arns

  dimensions = {
    FunctionName = module.processor.name
  }
}
