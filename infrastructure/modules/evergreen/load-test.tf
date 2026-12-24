locals {
  is_load_test = var.load_test != null
  with_faults  = try(var.load_test.faults, false)

  fake_stripe = local.is_load_test ? {
    STRIPE_STAND_IN_URL = trimsuffix(aws_lambda_function_url.fake_stripe[0].function_url, "/")
  } : {}

  faults_arn   = "arn:aws:s3:::evergreen-faults-${var.account_id}-us-east-1-an"
  faults_layer = local.with_faults ? ["arn:aws:lambda:us-east-1:211125607513:layer:aws-fis-extension-arm64:460"] : []
  faults_settings = local.with_faults ? {
    AWS_FIS_CONFIGURATION_LOCATION     = "${local.faults_arn}/${local.name}/"
    AWS_FIS_POLL_MAX_WAIT_MILLISECONDS = "2000"
    AWS_FIS_SLOW_POLL_INTERVAL_SECONDS = "5"
    AWS_LAMBDA_EXEC_WRAPPER            = "/opt/aws-fis/bootstrap"
  } : {}
}

moved {
  from = module.stripe_stand_in
  to   = module.fake_stripe
}

module "fake_stripe" {
  source = "../function"
  count  = local.is_load_test ? 1 : 0

  account_id            = var.account_id
  name                  = "${local.name}-stripe"
  boundary              = local.boundary
  package               = "${var.artifacts}/load-test.zip"
  release               = var.release
  handler               = "fake_stripe_api.handler"
  layers                = local.faults_layer
  memory_mb             = 512
  timeout_seconds       = 20
  log_retention_days    = var.log_retention_days
  environment_variables = local.faults_settings
}

moved {
  from = aws_lambda_function_url.stripe_stand_in
  to   = aws_lambda_function_url.fake_stripe
}

resource "aws_lambda_function_url" "fake_stripe" {
  #checkov:skip=CKV_AWS_258:Stripe's library can't sign requests for AWS, so the function checks the API key itself
  count = local.is_load_test ? 1 : 0

  function_name      = module.fake_stripe[0].name
  qualifier          = module.fake_stripe[0].alias
  authorization_type = "NONE"
}

moved {
  from = aws_lambda_permission.stripe_stand_in_url
  to   = aws_lambda_permission.fake_stripe_url
}

resource "aws_lambda_permission" "fake_stripe_url" {
  #checkov:skip=CKV_AWS_301:It only has customers of the load test, and the function checks the API key itself
  count = local.is_load_test ? 1 : 0

  statement_id           = "FunctionURLAllowPublicAccess"
  function_name          = module.fake_stripe[0].name
  qualifier              = module.fake_stripe[0].alias
  action                 = "lambda:InvokeFunctionUrl"
  principal              = "*"
  function_url_auth_type = "NONE"
}

moved {
  from = aws_lambda_permission.stripe_stand_in
  to   = aws_lambda_permission.fake_stripe
}

resource "aws_lambda_permission" "fake_stripe" {
  #checkov:skip=CKV_AWS_301:It only has customers of the load test, and the function checks the API key itself
  count = local.is_load_test ? 1 : 0

  statement_id             = "FunctionURLInvokeAllowPublicAccess"
  function_name            = module.fake_stripe[0].name
  qualifier                = module.fake_stripe[0].alias
  action                   = "lambda:InvokeFunction"
  principal                = "*"
  invoked_via_function_url = true
}

data "aws_iam_policy_document" "faults" {
  statement {
    sid       = "FindFaults"
    actions   = ["s3:ListBucket"]
    resources = [local.faults_arn]

    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["${local.name}/*"]
    }
  }

  statement {
    sid       = "ReadFaults"
    actions   = ["s3:GetObject"]
    resources = ["${local.faults_arn}/${local.name}/*"]
  }
}

resource "aws_iam_role_policy" "faults" {
  for_each = local.with_faults ? toset(["processor", "stripe", "webhook"]) : toset([])

  name   = "faults"
  role   = "${local.name}-${each.key}"
  policy = data.aws_iam_policy_document.faults.json

  depends_on = [module.processor, module.fake_stripe, module.webhook]
}
