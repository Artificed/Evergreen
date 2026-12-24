locals {
  late_payments             = "${local.name}-late-payments"
  late_payments_arn         = "arn:aws:states:us-east-1:${var.account_id}:stateMachine:${local.late_payments}"
  failed_workflows          = "${local.late_payments}-failed"
  failed_workflows_rule_arn = "arn:aws:events:us-east-1:${var.account_id}:rule/${local.failed_workflows}"
}

module "reminder" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-reminder"
  boundary           = local.boundary
  permissions        = data.aws_iam_policy_document.save_steps.json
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

data "aws_iam_policy_document" "late_payments_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [var.account_id]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [local.late_payments_arn]
    }
  }
}

data "aws_iam_policy_document" "late_payments" {
  statement {
    sid       = "StartTheSteps"
    actions   = ["lambda:InvokeFunction"]
    resources = [module.reminder.arn, module.timer.arn]
  }

  statement {
    sid       = "FinishWhatStartedWithoutTheAlias"
    actions   = ["lambda:InvokeFunction"]
    resources = [for arn in [module.reminder.arn, module.timer.arn] : trimsuffix(arn, ":live")]
  }

  statement {
    sid       = "EncryptExecutions"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:aws:states:stateMachineArn"
      values   = [local.late_payments_arn]
    }
  }

  statement {
    sid       = "EncryptLogs"
    actions   = ["kms:GenerateDataKey"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:SourceArn"
      values   = ["arn:aws:logs:us-east-1:${var.account_id}:*"]
    }
  }

  statement {
    sid = "DeliverLogs"
    actions = [
      "logs:CreateLogDelivery",
      "logs:DeleteLogDelivery",
      "logs:DescribeLogGroups",
      "logs:DescribeResourcePolicies",
      "logs:GetLogDelivery",
      "logs:ListLogDeliveries",
      "logs:PutResourcePolicy",
      "logs:UpdateLogDelivery",
    ]
    resources = ["*"]
  }

  statement {
    sid = "SendTraces"
    actions = [
      "xray:GetSamplingRules",
      "xray:GetSamplingTargets",
      "xray:PutTelemetryRecords",
      "xray:PutTraceSegments",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role" "late_payments" {
  name                 = local.late_payments
  assume_role_policy   = data.aws_iam_policy_document.late_payments_trust.json
  permissions_boundary = "arn:aws:iam::${var.account_id}:policy/${local.boundary}"
}

resource "aws_iam_role_policy" "late_payments" {
  name   = "permissions"
  role   = aws_iam_role.late_payments.id
  policy = data.aws_iam_policy_document.late_payments.json
}

resource "aws_cloudwatch_log_group" "late_payments" {
  name              = "/aws/vendedlogs/states/${local.late_payments}"
  retention_in_days = var.log_retention_days
}

resource "aws_sfn_state_machine" "late_payments" {
  #checkov:skip=CKV_AWS_285:The data of a run has the tokens that continue its steps
  name     = local.late_payments
  role_arn = aws_iam_role.late_payments.arn

  definition = templatefile("${path.module}/late-payments.asl.json", {
    reminder_arn = module.reminder.arn
    timer_arn    = module.timer.arn
  })

  encryption_configuration {
    type                              = "CUSTOMER_MANAGED_KMS_KEY"
    kms_key_id                        = data.aws_kms_key.data.arn
    kms_data_key_reuse_period_seconds = 900
  }

  logging_configuration {
    level                  = "ALL"
    include_execution_data = false
    log_destination        = "${aws_cloudwatch_log_group.late_payments.arn}:*"
  }

  tracing_configuration {
    enabled = true
  }

  depends_on = [aws_iam_role_policy.late_payments, module.reminder, module.timer]
}

resource "aws_cloudwatch_event_rule" "failed_workflows" {
  name        = local.failed_workflows
  description = "Keeps every late payment workflow that didn't reach its end."

  event_pattern = jsonencode({
    source        = ["aws.states"]
    "detail-type" = ["Step Functions Execution Status Change"]
    detail = {
      stateMachineArn = [local.late_payments_arn]
      status          = ["ABORTED", "FAILED", "TIMED_OUT"]
    }
  })
}

resource "aws_cloudwatch_event_target" "failed_workflows" {
  rule      = aws_cloudwatch_event_rule.failed_workflows.name
  target_id = "failures"
  arn       = aws_sqs_queue.failures.arn
}
