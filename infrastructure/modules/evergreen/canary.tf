locals {
  canary = "${local.name}-canary"
}

data "aws_iam_policy_document" "canary" {
  statement {
    sid       = "KeepItsOwnAccount"
    actions   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"]
    resources = [module.table.arn]

    condition {
      test     = "ForAllValues:StringLike"
      variable = "dynamodb:LeadingKeys"
      values   = ["CANARY"]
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
    sid       = "ReadTheSigningSecret"
    actions   = ["ssm:GetParameter"]
    resources = [local.webhook_secret_arn]
  }

  statement {
    sid       = "DecryptTheSigningSecret"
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
      values   = [local.webhook_secret_arn]
    }
  }
}

module "canary" {
  source = "../function"

  account_id         = var.account_id
  name               = local.canary
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.canary.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.canary.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 512
  timeout_seconds    = 180
  log_retention_days = var.log_retention_days

  environment_variables = {
    POWERTOOLS_SERVICE_NAME         = "canary"
    SITE_URL                        = module.site.url
    STRIPE_IS_CONNECTED             = tostring(!local.is_preview)
    STRIPE_WEBHOOK_SECRET_PARAMETER = local.webhook_secret
    TABLE_NAME                      = module.table.name
    WEBHOOK_URL                     = "${module.http_api.url}/webhooks/stripe"
  }
}

module "canary_schedule" {
  source = "../schedule"
  count  = local.is_preview ? 0 : 1

  account_id   = var.account_id
  name         = local.canary
  boundary     = local.boundary
  function_arn = module.canary.arn
  expression   = "rate(15 minutes)"
}

resource "aws_cloudwatch_metric_alarm" "canary" {
  count = local.is_preview ? 0 : 1

  alarm_name                = local.canary
  alarm_description         = "The canary uses the site like a visitor every 15 minutes. It failed three times in a row, or it didn't run. Runbook: ${local.runbooks}/canary.md"
  namespace                 = "AWS/Lambda"
  metric_name               = "Errors"
  statistic                 = "Sum"
  comparison_operator       = "GreaterThanOrEqualToThreshold"
  threshold                 = 3
  period                    = 900
  evaluation_periods        = 1
  treat_missing_data        = "missing"
  alarm_actions             = local.alarm_topic_arns
  insufficient_data_actions = local.alarm_topic_arns

  dimensions = {
    FunctionName = module.canary.name
    Resource     = "${module.canary.name}:${module.canary.alias}"
  }
}
