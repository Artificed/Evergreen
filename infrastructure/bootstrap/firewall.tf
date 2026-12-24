locals {
  firewall_read_actions = [
    "wafv2:GetWebACL",
    "wafv2:ListTagsForResource",
  ]
}

data "aws_iam_policy_document" "deploy_firewall" {
  #checkov:skip=CKV_AWS_356:AWS has no other way to name a plan
  for_each = local.deployed_from_main

  statement {
    sid = "ManageTheFirewall"
    actions = concat(local.firewall_read_actions, [
      "wafv2:CreateWebACL",
      "wafv2:DeleteWebACL",
      "wafv2:TagResource",
      "wafv2:UntagResource",
      "wafv2:UpdateWebACL",
    ])
    resources = ["arn:aws:wafv2:${local.regional}:global/webacl/${local.name_patterns[each.key]}/*"]
  }

  statement {
    sid = "UseTheRulesThatAwsKeepsUpToDate"
    actions = [
      "wafv2:CreateWebACL",
      "wafv2:UpdateWebACL",
    ]
    resources = ["arn:aws:wafv2:${local.regional}:global/managedruleset/*/*"]
  }

  statement {
    sid = "PlansOnlyAcceptAllResourcesAndNobodyMayApproveAPaidOne"
    actions = [
      "pricingplanmanager:CancelSubscription",
      "pricingplanmanager:CreateSubscription",
      "pricingplanmanager:GetSubscription",
    ]
    resources = ["*"]
  }

  statement {
    sid = "CheckingASiteBeforeItsPlanStartsOnlyAcceptsAllResources"
    actions = [
      "cloudwatch:GetMetricData",
      "shield:ListProtections",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "deploy_firewall" {
  for_each = local.deployed_from_main

  name        = "evergreen-deploy-firewall-${each.key}"
  description = "Lets GitHub Actions put a firewall in front of ${each.key} and pay for it with CloudFront's free plan."
  policy      = data.aws_iam_policy_document.deploy_firewall[each.key].json
}

resource "aws_iam_role_policy_attachment" "deploy_firewall" {
  for_each = local.deployed_from_main

  role       = aws_iam_role.deploy[each.key].name
  policy_arn = aws_iam_policy.deploy_firewall[each.key].arn
}
