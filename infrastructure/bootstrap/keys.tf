locals {
  groups = {
    preview    = "nonproduction"
    staging    = "nonproduction"
    production = "production"
  }

  groups_here = toset([for environment in var.environments : local.groups[environment]])
  key_aliases = { for group in local.groups_here : group => "alias/evergreen-${group}" }

  alarm_arns = {
    for group in local.groups_here : group => [
      for environment in var.environments :
      "arn:aws:cloudwatch:${local.regional}:alarm:${local.name_patterns[environment]}" if local.groups[environment] == group
    ]
  }
}

data "aws_iam_policy_document" "key" {
  #checkov:skip=CKV_AWS_109:In a key policy the resource is always the key itself
  #checkov:skip=CKV_AWS_111:In a key policy the resource is always the key itself
  #checkov:skip=CKV_AWS_356:In a key policy the resource is always the key itself
  for_each = local.groups_here

  statement {
    sid       = "IamPoliciesDecideWhoCanUseIt"
    actions   = ["kms:*"]
    resources = ["*"]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${var.account_id}:root"]
    }
  }

  statement {
    sid       = "AlarmsCanSendEncryptedAlerts"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey", "kms:GenerateDataKeyWithoutPlaintext"]
    resources = ["*"]

    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [var.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = local.alarm_arns[each.key]
    }
  }

  statement {
    sid       = "RulesCanFillEncryptedQueues"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = ["*"]

    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }
  }

  statement {
    sid       = "LogsOfWorkflowsCanBeDelivered"
    actions   = ["kms:Decrypt"]
    resources = ["*"]

    principals {
      type        = "Service"
      identifiers = ["delivery.logs.amazonaws.com"]
    }
  }
}

resource "aws_kms_key" "data" {
  for_each = local.groups_here

  description             = "Encrypts the tables, queues, alerts and secrets of ${each.key}."
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.key[each.key].json

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_kms_alias" "data" {
  for_each = local.groups_here

  name          = local.key_aliases[each.key]
  target_key_id = aws_kms_key.data[each.key].key_id
}
