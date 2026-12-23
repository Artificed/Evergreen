locals {
  cleanup         = "${local.name}-cleanup"
  cleanup_key_arn = "arn:aws:ssm:us-east-1:${var.account_id}:parameter${local.api_key}"
}

data "aws_iam_policy_document" "cleanup" {
  statement {
    sid       = "UserPoolsHaveRandomIdsSoTheTagDecides"
    actions   = ["cognito-idp:AdminDeleteUser", "cognito-idp:ListUsers"]
    resources = [local.user_pools]

    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/Environment"
      values   = [var.environment]
    }
  }

  statement {
    sid       = "ReadTheStripeKey"
    actions   = ["ssm:GetParameter"]
    resources = [local.cleanup_key_arn]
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
      values   = [local.cleanup_key_arn]
    }
  }
}

module "cleanup" {
  source = "../function"

  account_id         = var.account_id
  name               = local.cleanup
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.cleanup.json
  package            = "${var.artifacts}/functions.zip"
  handler            = "evergreen.cleanup.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 512
  timeout_seconds    = 300
  log_retention_days = var.log_retention_days

  environment_variables = {
    ENVIRONMENT             = var.environment
    POWERTOOLS_SERVICE_NAME = "cleanup"
    STRIPE_KEY_PARAMETER    = local.api_key
    USER_POOL_ID            = module.login.pool_id
  }
}

module "cleanup_schedule" {
  source = "../schedule"

  account_id    = var.account_id
  name          = local.cleanup
  boundary      = local.boundary
  function_name = module.cleanup.name
  expression    = "cron(17 3 * * ? *)"
}

resource "aws_cloudwatch_metric_alarm" "cleanup" {
  count = local.is_preview ? 0 : 1

  alarm_name          = local.cleanup
  alarm_description   = "The daily cleanup failed and so did both of its retries. Runbook: ${local.runbooks}/cleanup.md"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 3
  period              = 3600
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_topic_arns

  dimensions = {
    FunctionName = module.cleanup.name
  }
}
