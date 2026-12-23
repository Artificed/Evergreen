locals {
  api_key        = "/evergreen/${var.environment_type}/stripe/api-key"
  api_key_arn    = "arn:aws:ssm:us-east-1:${var.account_id}:parameter${local.api_key}"
  visitor_secret = "/evergreen/${var.environment_type}/visitor-secret"
  user_pools     = "arn:aws:cognito-idp:us-east-1:${var.account_id}:userpool/*"

  api_secret_arns = [
    local.api_key_arn,
    "arn:aws:ssm:us-east-1:${var.account_id}:parameter${local.visitor_secret}",
  ]
}

data "aws_iam_policy_document" "api" {
  dynamic "statement" {
    for_each = {
      ReadCustomers     = { actions = ["dynamodb:Query"], rows = ["CUSTOMER#*"] }
      CountDemoAccounts = { actions = ["dynamodb:UpdateItem"], rows = ["LIMIT#DEMO#*"] }
      KeepPlanChanges   = { actions = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], rows = ["CHANGE#*"] }
    }

    content {
      sid       = statement.key
      actions   = statement.value.actions
      resources = [module.table.arn]

      condition {
        test     = "ForAllValues:StringLike"
        variable = "dynamodb:LeadingKeys"
        values   = statement.value.rows
      }

      condition {
        test     = "Null"
        variable = "dynamodb:LeadingKeys"
        values   = ["false"]
      }
    }
  }

  statement {
    sid       = "SaveCustomersOnlyInOneTransaction"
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
      values   = ["CUSTOMER#*", "STRIPE#*"]
    }

    condition {
      test     = "Null"
      variable = "dynamodb:LeadingKeys"
      values   = ["false"]
    }
  }

  statement {
    sid       = "KeepAnswers"
    actions   = ["dynamodb:DeleteItem", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"]
    resources = [module.answers.arn]
  }

  statement {
    sid       = "OpenTheTables"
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
      values   = ["${local.name}-app", "${local.name}-idempotency"]
    }
  }

  statement {
    sid       = "SendEventsAgain"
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
    sid = "UserPoolsHaveRandomIdsSoTheTagDecides"
    actions = [
      "cognito-idp:AdminAddUserToGroup",
      "cognito-idp:AdminCreateUser",
      "cognito-idp:AdminInitiateAuth",
      "cognito-idp:AdminSetUserPassword",
    ]
    resources = [local.user_pools]

    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/Environment"
      values   = [var.environment]
    }
  }

  statement {
    sid       = "ReadTheStripeKeyAndTheVisitorSecret"
    actions   = ["ssm:GetParameter"]
    resources = local.api_secret_arns
  }

  statement {
    sid       = "DecryptTheStripeKeyAndTheVisitorSecret"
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
      values   = local.api_secret_arns
    }
  }
}

module "api" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-api"
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.api.json
  package            = "${var.artifacts}/api.zip"
  handler            = "evergreen.api.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 1024
  timeout_seconds    = 29
  log_retention_days = var.log_retention_days

  environment_variables = {
    ENVIRONMENT              = var.environment
    IDEMPOTENCY_TABLE_NAME   = module.answers.name
    ORIGIN_SECRET_HASHES     = join(",", module.site.origin_secret_hashes)
    PAGE_URL                 = "${module.site.url}/account"
    POWERTOOLS_SERVICE_NAME  = "api"
    QUEUE_URL                = module.events.url
    RELEASE                  = var.release
    STRIPE_KEY_PARAMETER     = local.api_key
    TABLE_NAME               = module.table.name
    USER_POOL_CLIENT_ID      = module.login.client_id
    USER_POOL_ID             = module.login.pool_id
    VISITOR_SECRET_PARAMETER = local.visitor_secret
  }
}
