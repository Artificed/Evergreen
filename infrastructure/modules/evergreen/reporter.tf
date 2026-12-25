locals {
  reporter = "${local.name}-reporter"
}

data "aws_iam_policy_document" "reporter" {
  source_policy_documents = [
    data.aws_iam_policy_document.decrypt_table.json,
    data.aws_iam_policy_document.use_rows["reporter"].json,
  ]

  statement {
    sid       = "ReadMetrics"
    actions   = ["cloudwatch:GetMetricStatistics"]
    resources = ["*"]
  }

  dynamic "statement" {
    for_each = local.is_preview ? [] : [local.alarms]

    content {
      sid       = "ReadAlarms"
      actions   = ["cloudwatch:DescribeAlarms"]
      resources = [for name in statement.value : "arn:aws:cloudwatch:us-east-1:${var.account_id}:alarm:${name}"]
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
    ALARMS      = jsonencode(local.alarms)
    ENVIRONMENT = var.environment
    OBJECTIVES = jsonencode({
      for name in keys(module.objective) : name => {
        goal    = local.objectives[name].target
        metric  = local.objectives[name].metric
        promise = local.objectives[name].description
      }
    })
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
