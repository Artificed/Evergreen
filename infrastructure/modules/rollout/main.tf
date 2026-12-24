data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["codedeploy.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [var.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:codedeploy:us-east-1:${var.account_id}:deploymentgroup:${var.name}/*"]
    }
  }
}

data "aws_iam_policy_document" "permissions" {
  statement {
    sid     = "ShiftTraffic"
    actions = ["lambda:GetAlias", "lambda:GetProvisionedConcurrencyConfig", "lambda:UpdateAlias"]
    resources = flatten([
      for function in values(var.functions) : [
        "arn:aws:lambda:us-east-1:${var.account_id}:function:${function}",
        "arn:aws:lambda:us-east-1:${var.account_id}:function:${function}:*",
      ]
    ])
  }

  statement {
    sid       = "CodeDeployAsksForEveryAlarm"
    actions   = ["cloudwatch:DescribeAlarms"]
    resources = ["arn:aws:cloudwatch:us-east-1:${var.account_id}:alarm:*"]
  }
}

resource "aws_iam_role" "this" {
  name                 = var.name
  assume_role_policy   = data.aws_iam_policy_document.trust.json
  permissions_boundary = "arn:aws:iam::${var.account_id}:policy/${var.boundary}"
}

resource "aws_iam_role_policy" "this" {
  name   = "permissions"
  role   = aws_iam_role.this.id
  policy = data.aws_iam_policy_document.permissions.json
}

resource "aws_cloudwatch_log_metric_filter" "errors" {
  for_each = var.step_by_step ? var.functions : {}

  name           = "errors"
  log_group_name = "/aws/lambda/${each.value}"
  pattern        = "{ $.level = \"ERROR\" }"

  metric_transformation {
    namespace = var.namespace
    name      = "Errors"
    value     = "1"

    dimensions = {
      release = "$.release"
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "errors" {
  count = var.step_by_step ? 1 : 0

  alarm_name          = var.name
  alarm_description   = "The newest release logged an error, so the traffic goes back to the one before. Runbook: ${var.runbook_url}"
  namespace           = var.namespace
  metric_name         = "Errors"
  statistic           = "Sum"
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  period              = 60
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"

  dimensions = {
    release = var.release
  }
}

resource "aws_codedeploy_app" "this" {
  name             = var.name
  compute_platform = "Lambda"
}

resource "aws_codedeploy_deployment_group" "function" {
  for_each = var.functions

  app_name               = aws_codedeploy_app.this.name
  deployment_group_name  = each.key
  service_role_arn       = aws_iam_role.this.arn
  deployment_config_name = var.step_by_step ? "CodeDeployDefault.LambdaCanary10Percent5Minutes" : "CodeDeployDefault.LambdaAllAtOnce"

  deployment_style {
    deployment_option = "WITH_TRAFFIC_CONTROL"
    deployment_type   = "BLUE_GREEN"
  }

  auto_rollback_configuration {
    enabled = true
    events  = concat(["DEPLOYMENT_FAILURE", "DEPLOYMENT_STOP_ON_REQUEST"], var.step_by_step ? ["DEPLOYMENT_STOP_ON_ALARM"] : [])
  }

  dynamic "alarm_configuration" {
    for_each = aws_cloudwatch_metric_alarm.errors

    content {
      alarms  = [alarm_configuration.value.alarm_name]
      enabled = true
    }
  }

  depends_on = [aws_iam_role_policy.this]
}
