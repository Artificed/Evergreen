data "aws_iam_policy_document" "reminder" {
  source_policy_documents = [
    data.aws_iam_policy_document.decrypt_table.json,
    data.aws_iam_policy_document.use_rows["reminder"].json,
  ]
}

module "reminder" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-reminder"
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.reminder.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.reminder.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 1024
  timeout_seconds    = 30
  log_retention_days = var.log_retention_days

  environment_variables = {
    POWERTOOLS_SERVICE_NAME = "reminder"
    TABLE_NAME              = module.table.name
  }
}
