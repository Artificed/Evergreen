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
      ReadCustomers                = { actions = ["dynamodb:BatchGetItem", "dynamodb:GetItem", "dynamodb:Query"], rows = ["CUSTOMER#*"] }
      FindCustomersByTheirStripeId = { actions = ["dynamodb:GetItem"], rows = ["STRIPE#*"] }
      CountDemoAccounts            = { actions = ["dynamodb:UpdateItem"], rows = ["LIMIT#DEMO#*"] }
      SetMoneyAsideForAnswers      = { actions = ["dynamodb:UpdateItem"], rows = ["LIMIT#ASSISTANT#*"] }
      SeeTheHealthOfTheSite        = { actions = ["dynamodb:GetItem", "dynamodb:Query"], rows = ["HEALTH", "RECONCILIATION"] }
      KeepPlanChanges              = { actions = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], rows = ["CHANGE#*"] }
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
    sid       = "ReadLists"
    actions   = ["dynamodb:Query"]
    resources = [module.table.lists_arn]
  }

  statement {
    sid       = "SeeTheNextStepOfWorkflowsWithoutTheirTokens"
    actions   = ["dynamodb:Query"]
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

    condition {
      test     = "ForAllValues:StringEquals"
      variable = "dynamodb:Attributes"
      values   = ["pk", "sk", "step"]
    }

    condition {
      test     = "StringEquals"
      variable = "dynamodb:Select"
      values   = ["SPECIFIC_ATTRIBUTES"]
    }
  }

  statement {
    sid       = "SeeWhetherWorkflowsAreRunning"
    actions   = ["states:DescribeExecution"]
    resources = ["${replace(local.late_payments_arn, ":stateMachine:", ":execution:")}:*"]
  }

  dynamic "statement" {
    for_each = {
      SaveCustomersOnlyInOneTransaction   = { action = "dynamodb:PutItem", rows = ["CUSTOMER#*", "OUTBOX#*", "STRIPE#*"] }
      ChangeQuestionsOnlyInOneTransaction = { action = "dynamodb:UpdateItem", rows = ["CUSTOMER#*"] }
    }

    content {
      sid       = statement.key
      actions   = [statement.value.action]
      resources = [module.table.arn]

      condition {
        test     = "ForAnyValue:StringEquals"
        variable = "dynamodb:EnclosingOperation"
        values   = ["TransactWriteItems"]
      }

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
    sid       = "SendEventsAgainAndQuestions"
    actions   = ["sqs:SendMessage"]
    resources = [module.events.arn, module.questions.arn]
  }

  statement {
    sid = "SendFailedEventsBack"
    actions = [
      "sqs:DeleteMessage",
      "sqs:GetQueueAttributes",
      "sqs:ListMessageMoveTasks",
      "sqs:ReceiveMessage",
      "sqs:StartMessageMoveTask",
    ]
    resources = [module.events.dead_letters_arn]
  }

  statement {
    sid       = "EncryptQueuedMessages"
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
  release            = var.release
  handler            = "evergreen.api.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 1024
  timeout_seconds    = 29
  log_retention_days = var.log_retention_days

  environment_variables = {
    DEAD_LETTERS_ARN         = module.events.dead_letters_arn
    DEAD_LETTERS_URL         = module.events.dead_letters_url
    ENVIRONMENT              = var.environment
    IDEMPOTENCY_TABLE_NAME   = module.answers.name
    LATE_PAYMENTS_ARN        = aws_sfn_state_machine.late_payments.arn
    LOGIN_URL                = module.login.url
    OPERATOR_CLIENT_ID       = module.login.client_ids.operator
    OPERATOR_PAGE_URL        = local.operator_page
    ORIGIN_SECRET_HASHES     = join(",", module.site.origin_secret_hashes)
    PAGE_URL                 = "${module.site.url}/account"
    POWERTOOLS_SERVICE_NAME  = "api"
    QUESTIONS_URL            = module.questions.url
    QUEUE_ARN                = module.events.arn
    QUEUE_URL                = module.events.url
    STRIPE_KEY_PARAMETER     = local.api_key
    TABLE_NAME               = module.table.name
    USER_POOL_CLIENT_ID      = module.login.client_ids.guest
    USER_POOL_ID             = module.login.pool_id
    VISITOR_SECRET_PARAMETER = local.visitor_secret
  }
}
