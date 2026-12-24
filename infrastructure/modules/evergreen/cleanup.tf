locals {
  cleanup = "${local.name}-cleanup"
}

data "aws_iam_policy_document" "cleanup" {
  source_policy_documents = [data.aws_iam_policy_document.read_secrets["cleanup"].json]

  statement {
    sid       = "DeleteUsers"
    actions   = ["cognito-idp:AdminDeleteUser", "cognito-idp:ListUsers"]
    resources = [local.user_pools]

    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/Environment"
      values   = [var.environment]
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
  release            = var.release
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

  account_id   = var.account_id
  name         = local.cleanup
  boundary     = local.boundary
  function_arn = module.cleanup.arn
  expression   = "cron(17 3 * * ? *)"
}

resource "aws_cloudwatch_metric_alarm" "cleanup" {
  count = local.is_preview ? 0 : 1

  alarm_name          = local.cleanup
  alarm_description   = "The daily cleanup and both of its retries failed. Runbook: ${local.runbook}#cleanup"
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
