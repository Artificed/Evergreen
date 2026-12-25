data "aws_iam_policy_document" "notifier" {
  source_policy_documents = [
    data.aws_iam_policy_document.decrypt_table.json,
    data.aws_iam_policy_document.keep_failures.json,
    data.aws_iam_policy_document.use_rows["notifier"].json,
  ]
}

module "notifier" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-notifier"
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.notifier.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.notifier.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 1024
  timeout_seconds    = 30
  log_retention_days = var.log_retention_days

  environment_variables = {
    POWERTOOLS_SERVICE_NAME = "notifier"
    TABLE_NAME              = module.table.name
  }
}

resource "aws_cloudwatch_metric_alarm" "notifier" {
  count = local.is_preview ? 0 : 1

  alarm_name          = "${local.name}-notifier"
  alarm_description   = "The notifier hasn't run for an hour. Runbook: ${local.runbook}#notifier"
  namespace           = "AWS/Lambda"
  metric_name         = "Invocations"
  statistic           = "Sum"
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  period              = 900
  evaluation_periods  = 4
  treat_missing_data  = "breaching"
  alarm_actions       = local.alarm_topic_arns
  ok_actions          = local.alarm_topic_arns

  dimensions = {
    FunctionName = module.notifier.name
  }
}
