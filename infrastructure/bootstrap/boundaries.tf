data "aws_iam_policy_document" "environment_boundary" {
  for_each = var.environments

  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:${local.regional}:log-group:/aws/lambda/${local.name_patterns[each.key]}"]
  }

  statement {
    sid       = "XRayOnlyAcceptsAllResources"
    actions   = ["xray:PutTelemetryRecords", "xray:PutTraceSegments"]
    resources = ["*"]
  }

  statement {
    sid       = "UseTables"
    actions   = ["dynamodb:UpdateItem"]
    resources = ["arn:aws:dynamodb:${local.regional}:table/${local.name_patterns[each.key]}"]
  }

  statement {
    sid       = "UseQueues"
    actions   = ["sqs:SendMessage"]
    resources = ["arn:aws:sqs:${local.regional}:${local.name_patterns[each.key]}"]
  }

  statement {
    sid       = "ReadSecrets"
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${local.regional}:parameter/evergreen/${each.key}/*"]
  }

  statement {
    sid       = "UseTheKeyWithTheRightAlias"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = ["arn:aws:kms:${local.regional}:key/*"]

    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "kms:ResourceAliases"
      values   = [local.key_aliases[local.groups[each.key]]]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["dynamodb.us-east-1.amazonaws.com", "sqs.us-east-1.amazonaws.com", "ssm.us-east-1.amazonaws.com"]
    }
  }
}

resource "aws_iam_policy" "environment_boundary" {
  for_each = var.environments

  name        = "evergreen-boundary-${each.key}"
  description = "The most that any role of ${each.key} can ever do."
  policy      = data.aws_iam_policy_document.environment_boundary[each.key].json
}
