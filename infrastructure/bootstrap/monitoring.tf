data "aws_iam_policy_document" "deploy_monitoring" {
  for_each = local.deployed_from_main

  statement {
    sid = "ManageMetricFilters"
    actions = concat(local.read_actions.metric_filters, [
      "logs:DeleteMetricFilter",
      "logs:PutMetricFilter",
    ])
    resources = local.log_group_arns[each.key]
  }

  statement {
    sid = "ManageDashboards"
    actions = concat(local.read_actions.dashboards, [
      "cloudwatch:DeleteDashboards",
      "cloudwatch:PutDashboard",
    ])
    resources = ["arn:aws:cloudwatch::${var.account_id}:dashboard/${local.name_patterns[each.key]}"]
  }

  statement {
    sid = "SavedQueriesOnlyAcceptAllResources"
    actions = concat(local.read_actions.saved_queries, [
      "logs:DeleteQueryDefinition",
      "logs:PutQueryDefinition",
    ])
    resources = ["*"]
  }
}

resource "aws_iam_policy" "deploy_monitoring" {
  for_each = local.deployed_from_main

  name        = "evergreen-deploy-monitoring-${each.key}"
  description = "Lets GitHub Actions deploy the dashboard, the metrics and the saved queries of ${each.key}."
  policy      = data.aws_iam_policy_document.deploy_monitoring[each.key].json
}

resource "aws_iam_role_policy_attachment" "deploy_monitoring" {
  for_each = local.deployed_from_main

  role       = aws_iam_role.deploy[each.key].name
  policy_arn = aws_iam_policy.deploy_monitoring[each.key].arn
}
