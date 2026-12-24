data "aws_iam_policy_document" "watcher" {
  source_policy_documents = [
    data.aws_iam_policy_document.read_customers.json,
    data.aws_iam_policy_document.keep_failures.json,
  ]

  statement {
    sid       = "EndWaits"
    actions   = ["dynamodb:Query", "dynamodb:UpdateItem"]
    resources = [module.table.arn]

    condition {
      test     = "ForAllValues:StringLike"
      variable = "dynamodb:LeadingKeys"
      values   = ["WAIT#*"]
    }

    condition {
      test     = "Null"
      variable = "dynamodb:LeadingKeys"
      values   = ["false"]
    }
  }

  statement {
    sid       = "ContinuingAStepOnlyAcceptsAllResources"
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
