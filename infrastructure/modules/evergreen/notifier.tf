data "aws_iam_policy_document" "notifier" {
  source_policy_documents = [
    data.aws_iam_policy_document.save_steps.json,
    data.aws_iam_policy_document.keep_failures.json,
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
