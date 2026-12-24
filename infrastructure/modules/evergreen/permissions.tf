locals {
  secrets = {
    api        = { name = "Secrets", arns = local.api_secret_arns }
    canary     = { name = "TheSigningSecret", arns = [local.webhook_secret_arn] }
    cleanup    = { name = "TheStripeKey", arns = [local.api_key_arn] }
    collector  = { name = "TheStripeKey", arns = [local.api_key_arn] }
    processor  = { name = "TheStripeKey", arns = [local.processor_key_arn] }
    reconciler = { name = "TheStripeKey", arns = [local.processor_key_arn] }
    refunder   = { name = "TheStripeKey", arns = [local.refunder_key_arn] }
    webhook    = { name = "TheSigningSecret", arns = [local.webhook_secret_arn] }
  }
}

data "aws_iam_policy_document" "read_secrets" {
  for_each = local.secrets

  statement {
    sid       = "Read${each.value.name}"
    actions   = ["ssm:GetParameter"]
    resources = each.value.arns
  }

  statement {
    sid       = "Decrypt${each.value.name}"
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
      values   = each.value.arns
    }
  }
}
