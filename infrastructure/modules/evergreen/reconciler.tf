locals {
  reconciler = "${local.name}-reconciler"
}

data "aws_iam_policy_document" "reconciler" {
  dynamic "statement" {
    for_each = {
      ListCustomers = { action = "dynamodb:Query", on = module.table.lists_arn, rows = ["CUSTOMERS"] }
      ReadCustomers = { action = "dynamodb:Query", on = module.table.arn, rows = ["CUSTOMER#*"] }
      LookForRows   = { action = "dynamodb:GetItem", on = module.table.arn, rows = ["CUSTOMER#*", "STRIPE#*"] }
    }

    content {
      sid       = statement.key
      actions   = [statement.value.action]
      resources = [statement.value.on]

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
    sid       = "SaveCorrectionsOnlyInOneTransaction"
    actions   = ["dynamodb:PutItem"]
    resources = [module.table.arn]

    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "dynamodb:EnclosingOperation"
      values   = ["TransactWriteItems"]
    }

    condition {
      test     = "ForAllValues:StringLike"
      variable = "dynamodb:LeadingKeys"
      values   = ["CUSTOMER#*", "OUTBOX#*", "RECONCILIATION", "STRIPE#*"]
    }

    condition {
      test     = "Null"
      variable = "dynamodb:LeadingKeys"
      values   = ["false"]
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

module "reconciler" {
  source = "../function"

  account_id         = var.account_id
  name               = local.reconciler
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.reconciler.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.reconciler.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 512
  timeout_seconds    = 600
  log_retention_days = var.log_retention_days

  environment_variables = {
    ENVIRONMENT             = var.environment
    POWERTOOLS_SERVICE_NAME = "reconciler"
    STRIPE_KEY_PARAMETER    = local.processor_key
    TABLE_NAME              = module.table.name
  }
}

module "reconciler_schedule" {
  source = "../schedule"
  count  = local.is_preview ? 0 : 1

  account_id   = var.account_id
  name         = local.reconciler
  boundary     = local.boundary
  function_arn = module.reconciler.arn
  expression   = "cron(47 3 * * ? *)"
}

resource "aws_cloudwatch_log_metric_filter" "differences" {
  for_each = local.is_preview ? {} : {
    corrected    = { message = "Corrected a customer", value = "1" }
    not_compared = { message = "Compared with Stripe", value = "$.failed" }
  }

  name           = each.key
  log_group_name = "/aws/lambda/${module.reconciler.name}"
  pattern        = "{ $.message = \"${each.value.message}\" }"

  metric_transformation {
    namespace = "Evergreen/${var.environment}"
    name      = "Differences"
    value     = each.value.value
  }
}

resource "aws_cloudwatch_metric_alarm" "reconciler" {
  count = local.is_preview ? 0 : 1

  alarm_name                = local.reconciler
  alarm_description         = "The nightly comparison with Stripe found an account that was different or couldn't be compared, or it didn't run. Runbook: ${local.runbooks}/different-from-stripe.md"
  namespace                 = "Evergreen/${var.environment}"
  metric_name               = "Differences"
  statistic                 = "Sum"
  comparison_operator       = "GreaterThanThreshold"
  threshold                 = 0
  period                    = 3600
  evaluation_periods        = 24
  datapoints_to_alarm       = 1
  treat_missing_data        = "missing"
  alarm_actions             = local.alarm_topic_arns
  insufficient_data_actions = local.alarm_topic_arns
}
