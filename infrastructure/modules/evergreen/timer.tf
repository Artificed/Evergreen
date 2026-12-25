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
    POWERTOOLS_SERVICE_NAME = "timer"
    TABLE_NAME              = module.table.name
  }
}
