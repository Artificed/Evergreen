locals {
  assistant_model_arn = "arn:aws:bedrock:us-east-1::foundation-model/openai.gpt-oss-120b-1:0"
  has_evals           = contains(var.environments, "preview")
}

data "aws_iam_policy_document" "evals_trust" {
  #checkov:skip=CKV_AWS_358:The subject has to match one exact repository and event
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
      values   = ["${local.github_subject}:pull_request"]
    }
  }
}

data "aws_iam_policy_document" "evals" {
  statement {
    sid       = "InvokeModel"
    actions   = ["bedrock:InvokeModel"]
    resources = [local.assistant_model_arn]
  }
}

resource "aws_iam_role" "evals" {
  count = local.has_evals ? 1 : 0

  name               = "evergreen-evals"
  description        = "Used by GitHub Actions to ask the assistant the test questions of a pull request."
  assume_role_policy = data.aws_iam_policy_document.evals_trust.json
}

resource "aws_iam_role_policy" "evals" {
  count = local.has_evals ? 1 : 0

  name   = "ask"
  role   = aws_iam_role.evals[0].id
  policy = data.aws_iam_policy_document.evals.json
}
