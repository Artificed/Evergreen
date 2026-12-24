locals {
  load_test      = "evergreen-pr-0"
  has_load_tests = contains(var.environments, "preview") ? 1 : 0

  faults_bucket       = "evergreen-faults-${var.account_id}-us-east-1-an"
  faults_bucket_arn   = "arn:aws:s3:::${local.faults_bucket}"
  faults_layer        = "arn:aws:lambda:us-east-1:211125607513:layer:aws-fis-extension-arm64"
  load_test_functions = "arn:aws:lambda:${local.regional}:function:${local.load_test}"

  faults = {
    functions-crash = {
      description = "A third of the webhooks and of the processor's runs fail after they did their work."
      functions   = ["processor", "webhook"]
      action      = "aws:lambda:invocation-error"
      minutes     = 2
      settings    = { invocationPercentage = "33", preventExecution = "false" }
    }
    stripe-is-down = {
      description = "Stripe answers every request with the status 503."
      functions   = ["stripe"]
      action      = "aws:lambda:invocation-http-integration-response"
      minutes     = 4
      settings = {
        contentTypeHeader    = "application/json"
        invocationPercentage = "100"
        preventExecution     = "true"
        statusCode           = "503"
      }
    }
    stripe-is-slow = {
      description = "Stripe takes 4 seconds longer for every request."
      functions   = ["stripe"]
      action      = "aws:lambda:invocation-add-delay"
      minutes     = 3
      settings    = { invocationPercentage = "100", startupDelayMilliseconds = "4000" }
    }
  }
}

resource "aws_s3_bucket" "faults" {
  #checkov:skip=CKV_AWS_18:Only load tests use it
  #checkov:skip=CKV_AWS_21:It only has faults that are active
  #checkov:skip=CKV_AWS_144:Everything runs in one region
  #checkov:skip=CKV_AWS_145:S3 already encrypts it with a key that AWS manages
  #checkov:skip=CKV2_AWS_62:The functions look for faults by themselves
  count = local.has_load_tests

  bucket           = local.faults_bucket
  bucket_namespace = "account-regional"
}

resource "aws_s3_bucket_public_access_block" "faults" {
  count = local.has_load_tests

  bucket                  = aws_s3_bucket.faults[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "faults" {
  count = local.has_load_tests

  bucket = aws_s3_bucket.faults[0].id

  rule {
    id     = "forget-old-faults"
    status = "Enabled"

    filter {}

    expiration {
      days = 1
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

data "aws_iam_policy_document" "faults_bucket" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [local.faults_bucket_arn, "${local.faults_bucket_arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "faults" {
  count = local.has_load_tests

  bucket = aws_s3_bucket.faults[0].id
  policy = data.aws_iam_policy_document.faults_bucket.json

  depends_on = [aws_s3_bucket_public_access_block.faults]
}

data "aws_iam_policy_document" "faults_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["fis.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [var.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:fis:${local.regional}:experiment/*"]
    }
  }
}

data "aws_iam_policy_document" "faults" {
  statement {
    sid       = "WriteFaults"
    actions   = ["s3:DeleteObject", "s3:PutObject"]
    resources = ["${local.faults_bucket_arn}/${local.load_test}/*"]
  }

  statement {
    sid       = "FindFunctions"
    actions   = ["lambda:GetFunction"]
    resources = [for name in ["processor", "stripe", "webhook"] : "${local.load_test_functions}-${name}"]
  }

  statement {
    sid       = "ReadTags"
    actions   = ["tag:GetResources"]
    resources = ["*"]
  }
}

resource "aws_iam_role" "faults" {
  count = local.has_load_tests

  name               = "evergreen-faults"
  description        = "Used by AWS Fault Injection Service to break the functions of a load test."
  assume_role_policy = data.aws_iam_policy_document.faults_trust.json
}

resource "aws_iam_role_policy" "faults" {
  count = local.has_load_tests

  name   = "break"
  role   = aws_iam_role.faults[0].id
  policy = data.aws_iam_policy_document.faults.json
}

resource "aws_iam_service_linked_role" "faults" {
  count = local.has_load_tests

  aws_service_name = "fis.amazonaws.com"
}

resource "aws_fis_experiment_template" "faults" {
  for_each = local.has_load_tests == 1 ? local.faults : {}

  description = each.value.description
  role_arn    = "arn:aws:iam::${var.account_id}:role/${aws_iam_role.faults[0].name}"
  tags        = { Name = each.key }

  dynamic "action" {
    for_each = each.value.functions

    content {
      name      = "${each.key}-${action.value}"
      action_id = each.value.action

      dynamic "parameter" {
        for_each = merge(each.value.settings, { duration = "PT${each.value.minutes}M" })

        content {
          key   = parameter.key
          value = parameter.value
        }
      }

      target {
        key   = "Functions"
        value = action.value
      }
    }
  }

  dynamic "target" {
    for_each = each.value.functions

    content {
      name           = target.value
      resource_type  = "aws:lambda:function"
      resource_arns  = ["${local.load_test_functions}-${target.value}"]
      selection_mode = "ALL"
    }
  }

  stop_condition {
    source = "none"
  }

  depends_on = [aws_iam_role_policy.faults]
}

data "aws_iam_policy_document" "load_test" {
  count = local.has_load_tests

  statement {
    sid       = "ReadTheSigningSecret"
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${local.regional}:parameter/evergreen/preview/stripe/webhook-secret"]
  }

  statement {
    sid       = "UseTable"
    actions   = ["dynamodb:BatchWriteItem", "dynamodb:Scan"]
    resources = ["arn:aws:dynamodb:${local.regional}:table/${local.load_test}-app"]
  }

  statement {
    sid       = "UseKey"
    actions   = ["kms:Decrypt"]
    resources = ["arn:aws:kms:${local.regional}:key/*"]

    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "kms:ResourceAliases"
      values   = [local.key_aliases[local.groups["preview"]]]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["dynamodb.us-east-1.amazonaws.com", "ssm.us-east-1.amazonaws.com"]
    }
  }

  statement {
    sid       = "ReadQueues"
    actions   = ["sqs:GetQueueAttributes", "sqs:GetQueueUrl"]
    resources = ["arn:aws:sqs:${local.regional}:${local.load_test}-events*"]
  }

  statement {
    sid     = "StartExperiments"
    actions = ["fis:StartExperiment"]
    resources = [
      "arn:aws:fis:${local.regional}:experiment-template/*",
      "arn:aws:fis:${local.regional}:experiment/*",
    ]
  }

  statement {
    sid       = "ReadExperiments"
    actions   = ["fis:GetExperiment"]
    resources = ["arn:aws:fis:${local.regional}:experiment/*"]
  }

  statement {
    sid       = "ListExperimentTemplates"
    actions   = ["fis:ListExperimentTemplates"]
    resources = ["*"]
  }
}

moved {
  from = aws_iam_role.drill
  to   = aws_iam_role.load_test
}

resource "aws_iam_role" "load_test" {
  count = local.has_load_tests

  name                 = "evergreen-load-test"
  description          = "Used by GitHub Actions to run a load test and check its results."
  assume_role_policy   = data.aws_iam_policy_document.deploy_trust["preview"].json
  max_session_duration = 7200
}

moved {
  from = aws_iam_role_policy.drill
  to   = aws_iam_role_policy.load_test
}

resource "aws_iam_role_policy" "load_test" {
  count = local.has_load_tests

  name   = "load-test"
  role   = aws_iam_role.load_test[0].id
  policy = data.aws_iam_policy_document.load_test[0].json
}
