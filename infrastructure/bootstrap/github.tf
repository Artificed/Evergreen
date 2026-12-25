locals {
  github_host    = "token.actions.githubusercontent.com"
  github_arn     = "arn:aws:iam::${var.account_id}:oidc-provider/${local.github_host}"
  github_subject = "repo:${var.github_repository}"

  deployed_from_main = setsubtract(var.environments, ["preview"])
}

resource "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_provider ? 1 : 0

  url            = "https://${local.github_host}"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "deploy_trust" {
  #checkov:skip=CKV_AWS_358:The subject has to match one exact repository and environment
  for_each = var.environments

  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.github_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.github_host}:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.github_host}:sub"
      values   = ["${local.github_subject}:environment:${each.key}"]
    }

    dynamic "condition" {
      for_each = contains(local.deployed_from_main, each.key) ? ["refs/heads/main"] : []

      content {
        test     = "StringEquals"
        variable = "${local.github_host}:ref"
        values   = [condition.value]
      }
    }
  }
}

resource "aws_iam_role" "deploy" {
  for_each = var.environments

  name               = "evergreen-deploy-${each.key}"
  description        = "Used by GitHub Actions to deploy ${each.key}."
  assume_role_policy = data.aws_iam_policy_document.deploy_trust[each.key].json
}

resource "aws_iam_role_policy" "deploy" {
  for_each = var.environments

  name   = "deploy"
  role   = aws_iam_role.deploy[each.key].id
  policy = data.aws_iam_policy_document.deploy[each.key].json
}

data "aws_iam_policy_document" "drift_trust" {
  #checkov:skip=CKV_AWS_358:The subject has to match one exact repository and environment
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.github_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.github_host}:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.github_host}:sub"
      values   = ["${local.github_subject}:ref:refs/heads/main"]
    }
  }
}

resource "aws_iam_role" "drift" {
  name               = "evergreen-drift"
  description        = "Used by the nightly drift check and the plan before a live release. It can only read."
  assume_role_policy = data.aws_iam_policy_document.drift_trust.json
}

resource "aws_iam_role_policy" "drift" {
  name   = "read"
  role   = aws_iam_role.drift.id
  policy = data.aws_iam_policy_document.drift.json
}
