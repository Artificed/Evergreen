locals {
  reporter = "${local.name}-reporter"
}

data "aws_iam_policy_document" "reporter" {
  statement {
    sid       = "ReadingMetricsOnlyAcceptsAllResources"
    actions   = ["cloudwatch:GetMetricStatistics"]
    resources = ["*"]
  }

  dynamic "statement" {
    for_each = local.is_preview ? [] : [local.alarms]

    content {
      sid       = "ReadTheAlarms"
      actions   = ["cloudwatch:DescribeAlarms"]
      resources = [for name in statement.value : "arn:aws:cloudwatch:us-east-1:${var.account_id}:alarm:${name}"]
    }
  }

  statement {
    sid       = "SaveTheHealth"
    actions   = ["dynamodb:PutItem"]
    resources = [module.table.arn]

    condition {
      test     = "ForAllValues:StringLike"
      variable = "dynamodb:LeadingKeys"
      values   = ["HEALTH"]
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
}

module "reporter" {
  source = "../function"

  account_id         = var.account_id
  name               = local.reporter
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.reporter.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.reporter.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 512
  timeout_seconds    = 60
  log_retention_days = var.log_retention_days

  environment_variables = {
    ALARMS                  = jsonencode(local.alarms)
    ENVIRONMENT             = var.environment
    OBJECTIVES              = jsonencode({ for name in keys(module.objective) : name => { for part in ["goal", "metric", "promise"] : part => local.objectives[name][part] } })
    POWERTOOLS_SERVICE_NAME = "reporter"
    TABLE_NAME              = module.table.name
  }
}

module "reporter_schedule" {
  source = "../schedule"
  count  = local.is_preview ? 0 : 1

  account_id   = var.account_id
  name         = local.reporter
  boundary     = local.boundary
  function_arn = module.reporter.arn
  expression   = "rate(15 minutes)"
}
