locals {
  is_drill    = var.drill != null
  with_faults = try(var.drill.faults, false)

  stripe_stand_in = local.is_drill ? {
    STRIPE_STAND_IN_URL = trimsuffix(aws_lambda_function_url.stripe_stand_in[0].function_url, "/")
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

module "stripe_stand_in" {
  source = "../function"
  count  = local.is_drill ? 1 : 0

  account_id            = var.account_id
  name                  = "${local.name}-stripe"
  boundary              = local.boundary
  package               = "${var.artifacts}/drills.zip"
  release               = var.release
  handler               = "stripe_stand_in.handler"
  layers                = local.faults_layer
  memory_mb             = 512
  timeout_seconds       = 20
  log_retention_days    = var.log_retention_days
  environment_variables = local.faults_settings
}

resource "aws_lambda_function_url" "stripe_stand_in" {
  #checkov:skip=CKV_AWS_258:Stripe's library can't sign requests for AWS, so the function checks the made-up key itself
  count = local.is_drill ? 1 : 0

  function_name      = module.stripe_stand_in[0].name
  qualifier          = module.stripe_stand_in[0].alias
  authorization_type = "NONE"
}

resource "aws_lambda_permission" "stripe_stand_in_url" {
  #checkov:skip=CKV_AWS_301:It only holds made-up customers, and the function checks the made-up key itself
  count = local.is_drill ? 1 : 0

  statement_id           = "AnyoneWithTheAddress"
  function_name          = module.stripe_stand_in[0].name
  qualifier              = module.stripe_stand_in[0].alias
  action                 = "lambda:InvokeFunctionUrl"
  principal              = "*"
  function_url_auth_type = "NONE"
}

resource "aws_lambda_permission" "stripe_stand_in" {
  #checkov:skip=CKV_AWS_301:It only holds made-up customers, and the function checks the made-up key itself
  count = local.is_drill ? 1 : 0

  statement_id             = "OnlyThroughTheAddress"
  function_name            = module.stripe_stand_in[0].name
  qualifier                = module.stripe_stand_in[0].alias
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

  depends_on = [module.processor, module.stripe_stand_in, module.webhook]
}
