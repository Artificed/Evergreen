locals {
  refunder_key     = "/evergreen/${var.environment_type}/stripe/refunder-key"
  refunder_key_arn = "arn:aws:ssm:us-east-1:${var.account_id}:parameter${local.refunder_key}"
}

data "aws_iam_policy_document" "refunder" {
  source_policy_documents = [
    data.aws_iam_policy_document.read_customers.json,
    data.aws_iam_policy_document.keep_failures.json,
  ]

  statement {
    sid       = "ReadRefunds"
    actions   = ["dynamodb:GetItem"]
    resources = [module.table.arn]

    condition {
      test     = "ForAllValues:StringLike"
      variable = "dynamodb:LeadingKeys"
      values   = ["CUSTOMER#*"]
    }

    condition {
      test     = "Null"
      variable = "dynamodb:LeadingKeys"
      values   = ["false"]
    }
  }

  statement {
    sid       = "FinishRefundsOnlyInOneTransaction"
    actions   = ["dynamodb:PutItem"]
    resources = [module.table.arn]

    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "dynamodb:EnclosingOperation"
      values   = ["TransactWriteItems"]
    }

    condition {
      test     = "ForAllValues:StringLike"
      variable = "dynamodb:LeadingKeys"
      values   = ["CUSTOMER#*"]
    }

    condition {
      test     = "Null"
      variable = "dynamodb:LeadingKeys"
      values   = ["false"]
    }
  }

  statement {
    sid       = "ReadTheStripeKey"
    actions   = ["ssm:GetParameter"]
    resources = [local.refunder_key_arn]
  }

  statement {
    sid       = "DecryptTheStripeKey"
    actions   = ["kms:Decrypt"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.us-east-1.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:PARAMETER_ARN"
      values   = [local.refunder_key_arn]
    }
  }
}

module "refunder" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-refunder"
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.refunder.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.refunder.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 1024
  timeout_seconds    = 60
  log_retention_days = var.log_retention_days

  environment_variables = {
    POWERTOOLS_SERVICE_NAME = "refunder"
    STRIPE_KEY_PARAMETER    = local.refunder_key
    TABLE_NAME              = module.table.name
  }
}
