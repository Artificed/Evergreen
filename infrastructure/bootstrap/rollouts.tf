data "aws_iam_policy_document" "deploy_rollouts" {
  for_each = var.environments

  statement {
    sid = "PublishVersionsBehindAnAlias"
    actions = [
      "lambda:CreateAlias",
      "lambda:DeleteAlias",
      "lambda:GetFunctionConfiguration",
      "lambda:PublishVersion",
      "lambda:UpdateAlias",
    ]
    resources = ["arn:aws:lambda:${local.regional}:function:${local.name_patterns[each.key]}"]
  }

  statement {
    sid       = "TryNewVersions"
    actions   = ["lambda:InvokeFunction"]
    resources = ["arn:aws:lambda:${local.regional}:function:${local.name_patterns[each.key]}"]
  }

  statement {
    sid = "ManageRollouts"
    actions = concat(local.read_actions.rollouts, [
      "codedeploy:CreateApplication",
      "codedeploy:CreateDeploymentGroup",
      "codedeploy:DeleteApplication",
      "codedeploy:DeleteDeploymentGroup",
      "codedeploy:TagResource",
      "codedeploy:UntagResource",
      "codedeploy:UpdateApplication",
      "codedeploy:UpdateDeploymentGroup",
    ])
    resources = local.rollout_arns[each.key]
  }

  statement {
    sid = "RollOut"
    actions = [
      "codedeploy:CreateDeployment",
      "codedeploy:GetApplicationRevision",
      "codedeploy:GetDeployment",
      "codedeploy:RegisterApplicationRevision",
    ]
    resources = local.rollout_arns[each.key]
  }

  statement {
    sid       = "UseTheRolloutsThatAwsOffers"
    actions   = ["codedeploy:GetDeploymentConfig"]
    resources = ["arn:aws:codedeploy:${local.regional}:deploymentconfig:CodeDeployDefault.Lambda*"]
  }

  dynamic "statement" {
    for_each = each.key == "preview" ? [] : ["StoppingARolloutOnlyAcceptsAllResources"]

    content {
      sid       = statement.value
      actions   = ["codedeploy:StopDeployment"]
      resources = ["*"]
    }
  }
}

resource "aws_iam_policy" "deploy_rollouts" {
  for_each = var.environments

  name        = "evergreen-deploy-rollouts-${each.key}"
  description = "Lets GitHub Actions shift the traffic of ${each.key} to a new release."
  policy      = data.aws_iam_policy_document.deploy_rollouts[each.key].json
}

resource "aws_iam_role_policy_attachment" "deploy_rollouts" {
  for_each = var.environments

  role       = aws_iam_role.deploy[each.key].name
  policy_arn = aws_iam_policy.deploy_rollouts[each.key].arn
}
