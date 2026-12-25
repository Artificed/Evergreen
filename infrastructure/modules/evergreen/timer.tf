data "aws_iam_policy_document" "timer" {
  source_policy_documents = [
    data.aws_iam_policy_document.decrypt_table.json,
    data.aws_iam_policy_document.use_rows["timer"].json,
  ]

  statement {
    sid       = "ContinueWorkflows"
    actions   = ["states:SendTaskSuccess"]
    resources = ["*"]
  }

  statement {
    sid       = "ScheduleWakeUps"
    actions   = ["scheduler:CreateSchedule"]
    resources = ["arn:aws:scheduler:us-east-1:${var.account_id}:schedule/${local.wake_ups}/*"]
  }

  statement {
    sid       = "PassWakeUpRole"
    actions   = ["iam:PassRole"]
    resources = [local.wake_ups_role_arn]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["scheduler.amazonaws.com"]
    }
  }
}

module "timer" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-timer"
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.timer.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.timer.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 1024
  timeout_seconds    = 30
  log_retention_days = var.log_retention_days

  environment_variables = {
    FAILURES_ARN            = aws_sqs_queue.failures.arn
    POWERTOOLS_SERVICE_NAME = "timer"
    SCHEDULE_GROUP_NAME     = aws_scheduler_schedule_group.wake_ups.name
    SCHEDULE_ROLE_ARN       = aws_iam_role.wake_ups.arn
    TABLE_NAME              = module.table.name
    WATCHER_ARN             = local.watcher_arn
  }
}
