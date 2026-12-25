data "aws_iam_policy_document" "watcher" {
  source_policy_documents = [
    data.aws_iam_policy_document.decrypt_table.json,
    data.aws_iam_policy_document.keep_failures.json,
    data.aws_iam_policy_document.use_rows["watcher"].json,
  ]

  statement {
    sid       = "ContinueWorkflows"
    actions   = ["states:SendTaskSuccess"]
    resources = ["*"]
  }

  statement {
    sid       = "StartWorkflows"
    actions   = ["states:StartExecution"]
    resources = [local.late_payments_arn]
  }
}

module "watcher" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-watcher"
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.watcher.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.watcher.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 1024
  timeout_seconds    = 30
  log_retention_days = var.log_retention_days

  environment_variables = {
    LATE_PAYMENTS_ARN       = aws_sfn_state_machine.late_payments.arn
    POWERTOOLS_SERVICE_NAME = "watcher"
    TABLE_NAME              = module.table.name
  }
}
