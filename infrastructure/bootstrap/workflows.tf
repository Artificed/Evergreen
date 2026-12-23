data "aws_iam_policy_document" "deploy_workflows" {
  for_each = var.environments

  statement {
    sid = "ManageWorkflows"
    actions = concat(local.read_actions.workflows, [
      "states:CreateStateMachine",
      "states:DeleteStateMachine",
      "states:TagResource",
      "states:UntagResource",
      "states:UpdateStateMachine",
    ])
    resources = ["arn:aws:states:${local.regional}:stateMachine:${local.name_patterns[each.key]}"]
  }

  statement {
    sid       = "CheckingAWorkflowOnlyAcceptsAllResources"
    actions   = ["states:ValidateStateMachineDefinition"]
    resources = ["*"]
  }

  dynamic "statement" {
    for_each = each.key == "preview" ? ["StopTheWorkflowsOfARemovedPreview"] : []

    content {
      sid     = statement.value
      actions = ["states:ListExecutions", "states:StopExecution"]
      resources = [
        "arn:aws:states:${local.regional}:execution:${local.name_patterns[each.key]}:*",
        "arn:aws:states:${local.regional}:stateMachine:${local.name_patterns[each.key]}",
      ]
    }
  }

  statement {
    sid       = "EncryptWorkflowsWithTheKey"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = ["arn:aws:kms:${local.regional}:key/*"]

    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "kms:ResourceAliases"
      values   = [local.key_aliases[local.groups[each.key]]]
    }

    condition {
      test     = "StringLike"
      variable = "kms:EncryptionContext:aws:states:stateMachineArn"
      values   = ["arn:aws:states:${local.regional}:stateMachine:${local.name_patterns[each.key]}"]
    }
  }

  statement {
    sid = "ManageRules"
    actions = concat(local.read_actions.rules, [
      "events:DeleteRule",
      "events:PutRule",
      "events:RemoveTargets",
      "events:TagResource",
      "events:UntagResource",
    ])
    resources = ["arn:aws:events:${local.regional}:rule/${local.name_patterns[each.key]}"]
  }

  statement {
    sid       = "RulesOnlyReachTheirOwnEnvironment"
    actions   = ["events:PutTargets"]
    resources = ["arn:aws:events:${local.regional}:rule/${local.name_patterns[each.key]}"]

    condition {
      test     = "ForAllValues:ArnLike"
      variable = "events:TargetArn"
      values = [
        "arn:aws:lambda:${local.regional}:function:${local.name_patterns[each.key]}",
        "arn:aws:sqs:${local.regional}:${local.name_patterns[each.key]}",
      ]
    }
  }
}

resource "aws_iam_policy" "deploy_workflows" {
  for_each = var.environments

  name        = "evergreen-deploy-workflows-${each.key}"
  description = "Lets GitHub Actions deploy the workflows and event rules of ${each.key}."
  policy      = data.aws_iam_policy_document.deploy_workflows[each.key].json
}

resource "aws_iam_role_policy_attachment" "deploy_workflows" {
  for_each = var.environments

  role       = aws_iam_role.deploy[each.key].name
  policy_arn = aws_iam_policy.deploy_workflows[each.key].arn
}
