resource "aws_cloudwatch_log_group" "this" {
  #checkov:skip=CKV_AWS_158:CloudWatch already encrypts the logs with a key that AWS manages
  #checkov:skip=CKV_AWS_338:Each environment sets its own number of days
  name              = "/aws/lambda/${var.name}"
  retention_in_days = var.log_retention_days
}

data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "permissions" {
  source_policy_documents = var.permissions[*]

  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:us-east-1:${var.account_id}:log-group:/aws/lambda/${var.name}:*"]
  }

  statement {
    sid       = "XRayOnlyAcceptsAllResources"
    actions   = ["xray:PutTelemetryRecords", "xray:PutTraceSegments"]
    resources = ["*"]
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

resource "aws_lambda_function" "this" {
  #checkov:skip=CKV_AWS_115:API Gateway, the triggers and the schedules limit how much runs at once
  #checkov:skip=CKV_AWS_116:API Gateway, the triggers and the workflow wait for the answer, a listener has a queue for what failed, and the daily cleanup finds what it missed the next day
  #checkov:skip=CKV_AWS_117:It only calls AWS services, which need no VPC
  #checkov:skip=CKV_AWS_173:The settings hold no secrets
  #checkov:skip=CKV_AWS_272:The release checks the signature of the build before it deploys
  function_name    = var.name
  role             = aws_iam_role.this.arn
  runtime          = "python3.14"
  architectures    = ["arm64"]
  handler          = var.handler
  filename         = var.package
  source_code_hash = filebase64sha256(var.package)
  layers           = var.layers
  memory_size      = var.memory_mb
  timeout          = var.timeout_seconds
  publish          = true

  environment {
    variables = merge(var.environment_variables, { RELEASE = var.release })
  }

  logging_config {
    log_group             = aws_cloudwatch_log_group.this.name
    log_format            = "JSON"
    application_log_level = "INFO"
    system_log_level      = "WARN"
  }

  tracing_config {
    mode = "Active"
  }

  depends_on = [aws_iam_role_policy.this]
}

resource "aws_lambda_alias" "live" {
  name             = "live"
  description      = "Leads to the version that gets the traffic."
  function_name    = aws_lambda_function.this.function_name
  function_version = aws_lambda_function.this.version

  lifecycle {
    ignore_changes = [function_version, routing_config]
  }
}
