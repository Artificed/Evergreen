locals {
  webhook_secret     = "/evergreen/${var.environment_type}/stripe/webhook-secret"
  webhook_secret_arn = "arn:aws:ssm:us-east-1:${var.account_id}:parameter${local.webhook_secret}"
}

data "aws_iam_policy_document" "webhook" {
  statement {
    sid       = "StoreEvents"
    actions   = ["dynamodb:UpdateItem"]
    resources = [module.table.arn]

    condition {
      test     = "ForAllValues:StringLike"
      variable = "dynamodb:LeadingKeys"
      values   = ["EVENT#*"]
    }

    condition {
      test     = "Null"
      variable = "dynamodb:LeadingKeys"
      values   = ["false"]
    }
  }

  statement {
    sid       = "OpenTheTable"
    actions   = ["kms:Decrypt"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["dynamodb.us-east-1.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:aws:dynamodb:tableName"
      values   = ["${local.name}-app"]
    }
  }

  statement {
    sid       = "QueueEvents"
    actions   = ["sqs:SendMessage"]
    resources = [module.events.arn]
  }

  statement {
    sid       = "EncryptQueuedEvents"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["sqs.us-east-1.amazonaws.com"]
    }
  }

  statement {
    sid       = "ReadTheSigningSecret"
    actions   = ["ssm:GetParameter"]
    resources = [local.webhook_secret_arn]
  }

  statement {
    sid       = "DecryptTheSigningSecret"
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
      values   = [local.webhook_secret_arn]
    }
  }
}

module "webhook" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-webhook"
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.webhook.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.webhook.handler.handler"
  layers             = concat([aws_lambda_layer_version.libraries.arn], local.faults_layer)
  memory_mb          = 1024
  timeout_seconds    = 25
  log_retention_days = var.log_retention_days

  environment_variables = merge(local.faults_settings, {
    POWERTOOLS_SERVICE_NAME         = "webhook"
    QUEUE_URL                       = module.events.url
    STRIPE_WEBHOOK_SECRET_PARAMETER = local.webhook_secret
    TABLE_NAME                      = module.table.name
  })
}
