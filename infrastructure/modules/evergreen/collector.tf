data "aws_iam_policy_document" "collector" {
  source_policy_documents = [
    data.aws_iam_policy_document.keep_failures.json,
    data.aws_iam_policy_document.read_secrets["collector"].json,
  ]
}

module "collector" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-collector"
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.collector.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.collector.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 1024
  timeout_seconds    = 60
  log_retention_days = var.log_retention_days

  environment_variables = {
    POWERTOOLS_SERVICE_NAME = "collector"
    STRIPE_KEY_PARAMETER    = local.api_key
  }
}
