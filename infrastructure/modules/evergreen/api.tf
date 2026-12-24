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
  source_policy_documents = [data.aws_iam_policy_document.read_secrets["api"].json]

  dynamic "statement" {
    for_each = {
      ReadCustomers           = { actions = ["dynamodb:BatchGetItem", "dynamodb:GetItem", "dynamodb:Query"], rows = ["CUSTOMER#*"] }
      FindCustomersByStripeId = { actions = ["dynamodb:GetItem"], rows = ["STRIPE#*"] }
      CountDemoAccounts       = { actions = ["dynamodb:UpdateItem"], rows = ["LIMIT#DEMO#*"] }
      ReserveAssistantBudget  = { actions = ["dynamodb:UpdateItem"], rows = ["LIMIT#ASSISTANT#*"] }
      ReadHealth              = { actions = ["dynamodb:GetItem", "dynamodb:Query"], rows = ["HEALTH", "RECONCILIATION"] }
      SavePlanChanges         = { actions = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], rows = ["CHANGE#*"] }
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
    sid       = "ReadWorkflowSteps"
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
    sid       = "DescribeWorkflows"
    actions   = ["states:DescribeExecution"]
    resources = ["${replace(local.late_payments_arn, ":stateMachine:", ":execution:")}:*"]
  }

  dynamic "statement" {
    for_each = {
      SaveCustomers   = { action = "dynamodb:PutItem", rows = ["CUSTOMER#*", "OUTBOX#*", "STRIPE#*"] }
      UpdateQuestions = { action = "dynamodb:UpdateItem", rows = ["CUSTOMER#*"] }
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
    sid       = "SaveIdempotencyRecords"
    actions   = ["dynamodb:DeleteItem", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"]
    resources = [module.idempotency.arn]
  }

  statement {
    sid       = "DecryptTables"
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
    sid       = "SendEventsAndQuestions"
    actions   = ["sqs:SendMessage"]
    resources = [module.events.arn, module.questions.arn]
  }

  statement {
    sid = "RedriveFailedEvents"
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
    sid = "ManageUsers"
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
    IDEMPOTENCY_TABLE_NAME   = module.idempotency.name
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

resource "aws_cloudwatch_log_metric_filter" "demo_accounts" {
  count = var.environment_type == "production" ? 1 : 0

  name           = "DemosRefused"
  log_group_name = "/aws/lambda/${module.api.name}"
  pattern        = "{ $.problem = \"demo-limit\" }"

  metric_transformation {
    namespace = local.metrics_namespace
    name      = "DemosRefused"
    value     = "1"
  }
}

resource "aws_cloudwatch_metric_alarm" "demo_accounts" {
  count = var.environment_type == "production" ? 1 : 0

  alarm_name          = "${local.name}-demo-accounts"
  alarm_description   = "A visitor couldn't start a demo, because the accounts of the day are used up. Runbook: ${local.runbook}#demo-accounts"
  namespace           = local.metrics_namespace
  metric_name         = "DemosRefused"
  statistic           = "Sum"
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  period              = 3600
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_topic_arns
}
