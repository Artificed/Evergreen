locals {
  assistant_model           = "gpt-oss-120b"
  assistant_model_arn       = "arn:aws:bedrock:us-east-1::foundation-model/openai.gpt-oss-120b-1:0"
  assistant_timeout_seconds = 60
}

module "questions" {
  source = "../event-queue"

  account_id                 = var.account_id
  name                       = "${local.name}-questions"
  key_arn                    = data.aws_kms_key.data.arn
  visibility_timeout_seconds = local.assistant_timeout_seconds + 30
  alarm_topic_arns           = local.alarm_topic_arns
  runbook_url                = "${local.runbooks}/assistant.md"
}

data "aws_iam_policy_document" "assistant" {
  source_policy_documents = [data.aws_iam_policy_document.save_steps.json]

  dynamic "statement" {
    for_each = {
      ReadQuestions               = { action = "dynamodb:GetItem", rows = ["CUSTOMER#*"] }
      GiveBackMoneyThatWasNotUsed = { action = "dynamodb:UpdateItem", rows = ["LIMIT#ASSISTANT#*"] }
    }

    content {
      sid       = statement.key
      actions   = [statement.value.action]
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
    sid       = "AllowTheNextQuestionOnlyInOneTransaction"
    actions   = ["dynamodb:UpdateItem"]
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
    sid       = "TakeQuestionsFromTheQueue"
    actions   = ["sqs:ChangeMessageVisibility", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ReceiveMessage"]
    resources = [module.questions.arn]
  }

  statement {
    sid       = "DecryptQueuedQuestions"
    actions   = ["kms:Decrypt"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["sqs.us-east-1.amazonaws.com"]
    }
  }

  statement {
    sid       = "AskOneModel"
    actions   = ["bedrock:InvokeModel"]
    resources = [local.assistant_model_arn]
  }

  statement {
    sid       = "TheAttackCheckOnlyAcceptsAllResources"
    actions   = ["bedrock:InvokeGuardrailChecks"]
    resources = ["*"]
  }
}

module "assistant" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-assistant"
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.assistant.json
  package            = "${var.artifacts}/functions.zip"
  release            = var.release
  handler            = "evergreen.assistant.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 1024
  timeout_seconds    = local.assistant_timeout_seconds
  log_retention_days = var.log_retention_days

  environment_variables = {
    MODEL                   = local.assistant_model
    POWERTOOLS_SERVICE_NAME = "assistant"
    TABLE_NAME              = module.table.name
  }
}

resource "aws_lambda_event_source_mapping" "questions" {
  event_source_arn = module.questions.arn
  function_name    = module.assistant.arn
  batch_size       = 1

  scaling_config {
    maximum_concurrency = 2
  }

  depends_on = [module.questions]
}

resource "aws_cloudwatch_log_metric_filter" "assistant" {
  for_each = local.is_preview ? {} : {
    AssistantBudgetUsed = { pattern = "{ $.budget_used >= 0 }", value = "$.budget_used" }
    AssistantFailures   = { pattern = "{ $.ending = \"failed\" || $.error = \"too_late\" }", value = "1" }
  }

  name           = each.key
  log_group_name = "/aws/lambda/${module.assistant.name}"
  pattern        = each.value.pattern

  metric_transformation {
    namespace = local.own_metrics
    name      = each.key
    value     = each.value.value
  }
}

resource "aws_cloudwatch_metric_alarm" "assistant_budget" {
  count = local.is_preview ? 0 : 1

  alarm_name          = "${local.name}-assistant-budget"
  alarm_description   = "The assistant has used 80% of the money for one day. Runbook: ${local.runbooks}/assistant.md"
  namespace           = local.own_metrics
  metric_name         = "AssistantBudgetUsed"
  statistic           = "Maximum"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 0.8
  period              = 3600
  evaluation_periods  = 24
  datapoints_to_alarm = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_topic_arns
}

resource "aws_cloudwatch_metric_alarm" "assistant_failures" {
  count = local.is_preview ? 0 : 1

  alarm_name          = "${local.name}-assistant-failures"
  alarm_description   = "The assistant couldn't answer 3 questions within an hour. Runbook: ${local.runbooks}/assistant.md"
  namespace           = local.own_metrics
  metric_name         = "AssistantFailures"
  statistic           = "Sum"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 3
  period              = 3600
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_topic_arns
}
