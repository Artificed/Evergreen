locals {
  regional   = "us-east-1:${var.account_id}"
  user_pools = "arn:aws:cognito-idp:${local.regional}:userpool/*"

  name_patterns = {
    preview    = "evergreen-pr-*"
    staging    = "evergreen-staging-*"
    production = "evergreen-production-*"
  }

  environment_tags = {
    preview    = "pr-*"
    staging    = "staging"
    production = "production"
  }

  log_group_arns = {
    for environment, pattern in local.name_patterns : environment => [
      "arn:aws:logs:${local.regional}:log-group:/aws/lambda/${pattern}",
      "arn:aws:logs:${local.regional}:log-group:/aws/vendedlogs/apigateway/${pattern}",
      "arn:aws:logs:${local.regional}:log-group:/aws/vendedlogs/states/${pattern}",
    ]
  }

  rollout_arns = {
    for environment, pattern in local.name_patterns : environment => [
      "arn:aws:codedeploy:${local.regional}:application:${pattern}",
      "arn:aws:codedeploy:${local.regional}:deploymentgroup:${pattern}",
    ]
  }

  state_deletes = {
    preview    = "preview/*"
    staging    = "staging/*.tflock"
    production = "production/*.tflock"
  }

  read_actions = {
    alarms = [
      "cloudwatch:DescribeAlarms",
      "cloudwatch:ListTagsForResource",
    ]
    dashboards = ["cloudwatch:GetDashboard"]
    event_buses = [
      "events:DescribeEventBus",
      "events:ListTagsForResource",
    ]
    functions = [
      "lambda:GetAlias",
      "lambda:GetFunction",
      "lambda:GetFunctionCodeSigningConfig",
      "lambda:GetFunctionEventInvokeConfig",
      "lambda:GetPolicy",
      "lambda:ListTags",
      "lambda:ListVersionsByFunction",
    ]
    metric_filters = ["logs:DescribeMetricFilters"]
    queues = [
      "sqs:GetQueueAttributes",
      "sqs:ListQueueTags",
    ]
    roles = [
      "iam:GetRole",
      "iam:GetRolePolicy",
      "iam:ListAttachedRolePolicies",
      "iam:ListInstanceProfilesForRole",
      "iam:ListRolePolicies",
    ]
    rollouts = [
      "codedeploy:GetApplication",
      "codedeploy:GetDeploymentGroup",
      "codedeploy:ListTagsForResource",
    ]
    rules = [
      "events:DescribeRule",
      "events:ListTagsForResource",
      "events:ListTargetsByRule",
    ]
    saved_queries = ["logs:DescribeQueryDefinitions"]
    schedules = [
      "scheduler:GetSchedule",
      "scheduler:GetScheduleGroup",
      "scheduler:ListTagsForResource",
    ]
    tables = [
      "dynamodb:DescribeContinuousBackups",
      "dynamodb:DescribeTable",
      "dynamodb:DescribeTimeToLive",
      "dynamodb:ListTagsOfResource",
    ]
    user_pools = [
      "cognito-idp:DescribeManagedLoginBranding",
      "cognito-idp:DescribeManagedLoginBrandingByClient",
      "cognito-idp:DescribeResourceServer",
      "cognito-idp:DescribeUserPool",
      "cognito-idp:DescribeUserPoolClient",
      "cognito-idp:GetGroup",
      "cognito-idp:GetUserPoolMfaConfig",
      "cognito-idp:ListTagsForResource",
      "cognito-idp:ListUserPoolClients",
    ]
    workflows = [
      "states:DescribeStateMachine",
      "states:ListStateMachineVersions",
      "states:ListTagsForResource",
    ]
  }
}

data "aws_iam_policy_document" "deploy" {
  #checkov:skip=CKV_AWS_356:AWS looks for a deleted trigger in all resources
  for_each = var.environments

  statement {
    sid       = "FindState"
    actions   = ["s3:ListBucket"]
    resources = [local.state_bucket_arn]
  }

  statement {
    sid       = "SaveState"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${local.state_bucket_arn}/${each.key}/*"]
  }

  statement {
    sid       = "UnlockState"
    actions   = ["s3:DeleteObject"]
    resources = ["${local.state_bucket_arn}/${local.state_deletes[each.key]}"]
  }

  statement {
    sid = "ManageFunctions"
    actions = concat(local.read_actions.functions, [
      "lambda:AddPermission",
      "lambda:CreateFunction",
      "lambda:DeleteFunction",
      "lambda:DeleteFunctionEventInvokeConfig",
      "lambda:PutFunctionEventInvokeConfig",
      "lambda:RemovePermission",
      "lambda:TagResource",
      "lambda:UntagResource",
      "lambda:UpdateFunctionCode",
      "lambda:UpdateFunctionConfiguration",
    ])
    resources = ["arn:aws:lambda:${local.regional}:function:${local.name_patterns[each.key]}"]
  }

  statement {
    sid       = "CreatingTriggersOnlyAcceptsAllResources"
    actions   = ["lambda:CreateEventSourceMapping"]
    resources = ["*"]

    condition {
      test     = "ArnLike"
      variable = "lambda:FunctionArn"
      values   = ["arn:aws:lambda:${local.regional}:function:${local.name_patterns[each.key]}"]
    }
  }

  statement {
    sid       = "ChangeTriggers"
    actions   = ["lambda:DeleteEventSourceMapping", "lambda:UpdateEventSourceMapping"]
    resources = ["arn:aws:lambda:${local.regional}:event-source-mapping:*"]

    condition {
      test     = "ArnLike"
      variable = "lambda:FunctionArn"
      values   = ["arn:aws:lambda:${local.regional}:function:${local.name_patterns[each.key]}"]
    }

    condition {
      test     = "StringLike"
      variable = "aws:ResourceTag/Environment"
      values   = [local.environment_tags[each.key]]
    }
  }

  statement {
    sid       = "TagTriggers"
    actions   = ["lambda:TagResource", "lambda:UntagResource"]
    resources = ["arn:aws:lambda:${local.regional}:event-source-mapping:*"]

    dynamic "condition" {
      for_each = toset(["aws:RequestTag/Environment", "aws:ResourceTag/Environment"])

      content {
        test     = "StringLikeIfExists"
        variable = condition.key
        values   = [local.environment_tags[each.key]]
      }
    }
  }

  statement {
    sid       = "ReadTriggerTags"
    actions   = ["lambda:ListTags"]
    resources = ["arn:aws:lambda:${local.regional}:event-source-mapping:*"]
  }

  statement {
    sid       = "FindingDeletedTriggersOnlyAcceptsAllResources"
    actions   = ["lambda:GetEventSourceMapping"]
    resources = ["*"]
  }

  dynamic "statement" {
    for_each = each.key == "preview" ? ["stripe"] : []

    content {
      sid = "GiveTheStandInForStripeAnAddress"
      actions = [
        "lambda:CreateFunctionUrlConfig",
        "lambda:DeleteFunctionUrlConfig",
        "lambda:GetFunctionUrlConfig",
      ]
      resources = ["${local.drill_functions}-${statement.value}:live"]
    }
  }

  dynamic "statement" {
    for_each = each.key == "preview" ? [local.faults_layer] : []

    content {
      sid       = "UseTheLayerThatBreaksFunctions"
      actions   = ["lambda:GetLayerVersion"]
      resources = ["${statement.value}:*"]
    }
  }

  statement {
    sid = "ManageLayers"
    actions = [
      "lambda:DeleteLayerVersion",
      "lambda:GetLayerVersion",
      "lambda:PublishLayerVersion",
    ]
    resources = ["arn:aws:lambda:${local.regional}:layer:${local.name_patterns[each.key]}"]
  }

  statement {
    sid = "ManageRoles"
    actions = concat(local.read_actions.roles, [
      "iam:DeleteRole",
      "iam:TagRole",
      "iam:UntagRole",
    ])
    resources = ["arn:aws:iam::${var.account_id}:role/${local.name_patterns[each.key]}"]
  }

  statement {
    sid = "GrantOnlyInsideTheBoundary"
    actions = [
      "iam:CreateRole",
      "iam:DeleteRolePolicy",
      "iam:PutRolePermissionsBoundary",
      "iam:PutRolePolicy",
      "iam:UpdateAssumeRolePolicy",
    ]
    resources = ["arn:aws:iam::${var.account_id}:role/${local.name_patterns[each.key]}"]

    condition {
      test     = "StringEquals"
      variable = "iam:PermissionsBoundary"
      values   = ["arn:aws:iam::${var.account_id}:policy/evergreen-boundary-${each.key}"]
    }
  }

  statement {
    sid       = "GiveRolesOnlyToTheseServices"
    actions   = ["iam:PassRole"]
    resources = ["arn:aws:iam::${var.account_id}:role/${local.name_patterns[each.key]}"]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["codedeploy.amazonaws.com", "lambda.amazonaws.com", "scheduler.amazonaws.com", "states.amazonaws.com"]
    }
  }

  statement {
    sid = "ManageLogGroups"
    actions = [
      "logs:CreateLogGroup",
      "logs:DeleteLogGroup",
      "logs:DeleteRetentionPolicy",
      "logs:ListTagsForResource",
      "logs:PutRetentionPolicy",
      "logs:TagResource",
      "logs:UntagResource",
    ]
    resources = local.log_group_arns[each.key]
  }

  statement {
    sid = "ManageTables"
    actions = concat(local.read_actions.tables, each.key == "preview" ? ["dynamodb:DeleteTable"] : [], [
      "dynamodb:CreateTable",
      "dynamodb:TagResource",
      "dynamodb:UntagResource",
      "dynamodb:UpdateContinuousBackups",
      "dynamodb:UpdateTable",
      "dynamodb:UpdateTimeToLive",
    ])
    resources = ["arn:aws:dynamodb:${local.regional}:table/${local.name_patterns[each.key]}"]
  }

  statement {
    sid = "ManageQueues"
    actions = concat(local.read_actions.queues, [
      "sqs:CreateQueue",
      "sqs:DeleteQueue",
      "sqs:SetQueueAttributes",
      "sqs:TagQueue",
      "sqs:UntagQueue",
    ])
    resources = ["arn:aws:sqs:${local.regional}:${local.name_patterns[each.key]}"]
  }

  statement {
    sid = "ManageEventBuses"
    actions = concat(local.read_actions.event_buses, [
      "events:CreateEventBus",
      "events:DeleteEventBus",
      "events:TagResource",
      "events:UntagResource",
      "events:UpdateEventBus",
    ])
    resources = ["arn:aws:events:${local.regional}:event-bus/${local.name_patterns[each.key]}"]
  }

  statement {
    sid = "ManageSchedules"
    actions = concat(local.read_actions.schedules, [
      "scheduler:CreateSchedule",
      "scheduler:CreateScheduleGroup",
      "scheduler:DeleteSchedule",
      "scheduler:DeleteScheduleGroup",
      "scheduler:TagResource",
      "scheduler:UntagResource",
      "scheduler:UpdateSchedule",
    ])
    resources = [
      "arn:aws:scheduler:${local.regional}:schedule-group/${local.name_patterns[each.key]}",
      "arn:aws:scheduler:${local.regional}:schedule/${local.name_patterns[each.key]}/*",
    ]
  }

  statement {
    sid       = "CreatingUserPoolsOnlyAcceptsAllResources"
    actions   = ["cognito-idp:CreateUserPool"]
    resources = ["*"]

    condition {
      test     = "StringLike"
      variable = "aws:RequestTag/Environment"
      values   = [local.environment_tags[each.key]]
    }
  }

  statement {
    sid = "UserPoolsHaveRandomIdsSoTheTagDecides"
    actions = concat(each.key == "preview" ? ["cognito-idp:DeleteUserPool"] : [], [
      "cognito-idp:CreateGroup",
      "cognito-idp:CreateManagedLoginBranding",
      "cognito-idp:CreateResourceServer",
      "cognito-idp:CreateUserPoolClient",
      "cognito-idp:CreateUserPoolDomain",
      "cognito-idp:DeleteGroup",
      "cognito-idp:DeleteManagedLoginBranding",
      "cognito-idp:DeleteResourceServer",
      "cognito-idp:DeleteUserPoolClient",
      "cognito-idp:DeleteUserPoolDomain",
      "cognito-idp:SetUserPoolMfaConfig",
      "cognito-idp:UpdateGroup",
      "cognito-idp:UpdateManagedLoginBranding",
      "cognito-idp:UpdateResourceServer",
      "cognito-idp:UpdateUserPool",
      "cognito-idp:UpdateUserPoolClient",
      "cognito-idp:UpdateUserPoolDomain",
    ])
    resources = [local.user_pools]

    condition {
      test     = "StringLike"
      variable = "aws:ResourceTag/Environment"
      values   = [local.environment_tags[each.key]]
    }
  }

  statement {
    sid       = "TagUserPoolsWithRandomIds"
    actions   = ["cognito-idp:TagResource", "cognito-idp:UntagResource"]
    resources = [local.user_pools]

    dynamic "condition" {
      for_each = toset(["aws:RequestTag/Environment", "aws:ResourceTag/Environment"])

      content {
        test     = "StringLikeIfExists"
        variable = condition.key
        values   = [local.environment_tags[each.key]]
      }
    }
  }

  statement {
    sid       = "ReadUserPoolsWithRandomIds"
    actions   = local.read_actions.user_pools
    resources = [local.user_pools]
  }

  statement {
    sid = "ManageAlarms"
    actions = concat(local.read_actions.alarms, [
      "cloudwatch:DeleteAlarms",
      "cloudwatch:TagResource",
      "cloudwatch:UntagResource",
    ])
    resources = ["arn:aws:cloudwatch:${local.regional}:alarm:${local.name_patterns[each.key]}"]
  }

  statement {
    sid       = "AlarmsCanOnlySendAlerts"
    actions   = ["cloudwatch:PutMetricAlarm"]
    resources = ["arn:aws:cloudwatch:${local.regional}:alarm:${local.name_patterns[each.key]}"]

    condition {
      test     = "ForAllValues:StringEquals"
      variable = "cloudwatch:AlarmActions"
      values   = [each.key == "preview" ? "previews send no alerts" : local.alert_topic_arns[local.groups[each.key]]]
    }
  }

  statement {
    sid       = "FindTheKeyByItsAlias"
    actions   = ["kms:DescribeKey"]
    resources = ["arn:aws:kms:${local.regional}:key/*"]

    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "kms:ResourceAliases"
      values   = [local.key_aliases[local.groups[each.key]]]
    }
  }

  statement {
    sid = "EncryptTablesWithTheKey"
    actions = [
      "kms:CreateGrant",
      "kms:Decrypt",
      "kms:Encrypt",
      "kms:GenerateDataKey",
      "kms:GenerateDataKeyWithoutPlaintext",
      "kms:ReEncryptFrom",
      "kms:ReEncryptTo",
    ]
    resources = ["arn:aws:kms:${local.regional}:key/*"]

    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "kms:ResourceAliases"
      values   = [local.key_aliases[local.groups[each.key]]]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["dynamodb.us-east-1.amazonaws.com"]
    }
  }

  statement {
    sid = "ManageHttpApis"
    actions = [
      "apigateway:DELETE",
      "apigateway:GET",
      "apigateway:PATCH",
      "apigateway:POST",
      "apigateway:PUT",
    ]
    resources = [
      "arn:aws:apigateway:us-east-1::/apis",
      "arn:aws:apigateway:us-east-1::/apis/*",
      "arn:aws:apigateway:us-east-1::/tags/*",
    ]
  }

  statement {
    sid       = "LeaveOtherEnvironmentsAlone"
    effect    = "Deny"
    actions   = ["apigateway:*"]
    resources = ["arn:aws:apigateway:us-east-1::/apis/*"]

    condition {
      test     = "Null"
      variable = "aws:ResourceTag/Environment"
      values   = ["false"]
    }

    condition {
      test     = "StringNotLike"
      variable = "aws:ResourceTag/Environment"
      values   = [local.environment_tags[each.key]]
    }
  }

  statement {
    sid = "TheseOnlyAcceptAllResources"
    actions = [
      "access-analyzer:ValidatePolicy",
      "cognito-idp:DescribeUserPoolDomain",
      "logs:CreateLogDelivery",
      "logs:DeleteLogDelivery",
      "logs:DescribeLogGroups",
      "logs:DescribeResourcePolicies",
      "logs:GetLogDelivery",
      "logs:ListLogDeliveries",
      "logs:PutResourcePolicy",
      "logs:UpdateLogDelivery",
      "tag:GetResources",
    ]
    resources = ["*"]
  }
}

data "aws_iam_policy_document" "drift" {
  #checkov:skip=CKV_AWS_356:AWS looks for a deleted trigger in all resources
  statement {
    sid       = "FindState"
    actions   = ["s3:ListBucket"]
    resources = [local.state_bucket_arn]
  }

  statement {
    sid       = "ReadState"
    actions   = ["s3:GetObject"]
    resources = [for environment in var.environments : "${local.state_bucket_arn}/${environment}/*"]
  }

  statement {
    sid       = "ReadFunctions"
    actions   = concat(local.read_actions.functions, ["lambda:GetLayerVersion"])
    resources = ["arn:aws:lambda:${local.regional}:function:evergreen-*", "arn:aws:lambda:${local.regional}:layer:evergreen-*"]
  }

  statement {
    sid       = "ReadRollouts"
    actions   = local.read_actions.rollouts
    resources = ["arn:aws:codedeploy:${local.regional}:application:evergreen-*", "arn:aws:codedeploy:${local.regional}:deploymentgroup:evergreen-*"]
  }

  statement {
    sid       = "ReadTriggerTags"
    actions   = ["lambda:ListTags"]
    resources = ["arn:aws:lambda:${local.regional}:event-source-mapping:*"]
  }

  statement {
    sid       = "FindingDeletedTriggersOnlyAcceptsAllResources"
    actions   = ["lambda:GetEventSourceMapping"]
    resources = ["*"]
  }

  statement {
    sid       = "ReadRoles"
    actions   = local.read_actions.roles
    resources = ["arn:aws:iam::${var.account_id}:role/evergreen-*"]
  }

  statement {
    sid       = "ReadTables"
    actions   = local.read_actions.tables
    resources = ["arn:aws:dynamodb:${local.regional}:table/evergreen-*"]
  }

  statement {
    sid       = "ReadQueues"
    actions   = local.read_actions.queues
    resources = ["arn:aws:sqs:${local.regional}:evergreen-*"]
  }

  statement {
    sid       = "ReadEventBuses"
    actions   = local.read_actions.event_buses
    resources = ["arn:aws:events:${local.regional}:event-bus/evergreen-*"]
  }

  statement {
    sid       = "ReadRules"
    actions   = local.read_actions.rules
    resources = ["arn:aws:events:${local.regional}:rule/evergreen-*"]
  }

  statement {
    sid       = "ReadWorkflows"
    actions   = local.read_actions.workflows
    resources = ["arn:aws:states:${local.regional}:stateMachine:evergreen-*"]
  }

  statement {
    sid       = "CheckingAWorkflowOnlyAcceptsAllResources"
    actions   = ["states:ValidateStateMachineDefinition"]
    resources = ["*"]
  }

  statement {
    sid       = "DecryptWorkflows"
    actions   = ["kms:Decrypt"]
    resources = ["arn:aws:kms:${local.regional}:key/*"]

    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "kms:ResourceAliases"
      values   = values(local.key_aliases)
    }

    condition {
      test     = "StringLike"
      variable = "kms:EncryptionContext:aws:states:stateMachineArn"
      values   = ["arn:aws:states:${local.regional}:stateMachine:evergreen-*"]
    }
  }

  statement {
    sid       = "ReadSchedules"
    actions   = local.read_actions.schedules
    resources = ["arn:aws:scheduler:${local.regional}:schedule-group/evergreen-*", "arn:aws:scheduler:${local.regional}:schedule/evergreen-*"]
  }

  statement {
    sid       = "ReadUserPoolsWithRandomIds"
    actions   = local.read_actions.user_pools
    resources = [local.user_pools]
  }

  statement {
    sid       = "ReadingALoginAddressOnlyAcceptsAllResources"
    actions   = ["cognito-idp:DescribeUserPoolDomain"]
    resources = ["*"]
  }

  statement {
    sid       = "ReadAlarms"
    actions   = local.read_actions.alarms
    resources = ["arn:aws:cloudwatch:${local.regional}:alarm:evergreen-*"]
  }

  statement {
    sid       = "ReadDashboards"
    actions   = local.read_actions.dashboards
    resources = ["arn:aws:cloudwatch::${var.account_id}:dashboard/evergreen-*"]
  }

  statement {
    sid       = "FindTheKeysByTheirAlias"
    actions   = ["kms:DescribeKey"]
    resources = ["arn:aws:kms:${local.regional}:key/*"]

    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "kms:ResourceAliases"
      values   = values(local.key_aliases)
    }
  }

  statement {
    sid       = "ReadHttpApis"
    actions   = ["apigateway:GET"]
    resources = ["arn:aws:apigateway:us-east-1::/apis/*", "arn:aws:apigateway:us-east-1::/tags/*"]
  }

  statement {
    sid       = "ReadLogGroups"
    actions   = concat(local.read_actions.metric_filters, ["logs:ListTagsForResource"])
    resources = ["arn:aws:logs:${local.regional}:log-group:/aws/*/evergreen-*"]
  }

  statement {
    sid       = "ListingLogGroupsAndSavedQueriesOnlyAcceptsAllResources"
    actions   = concat(local.read_actions.saved_queries, ["logs:DescribeLogGroups"])
    resources = ["*"]
  }
}

data "aws_iam_policy_document" "boundary" {
  statement {
    sid     = "WriteLogs"
    actions = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = [
      "arn:aws:logs:${local.regional}:log-group:/aws/lambda/evergreen-*",
    ]
  }

  statement {
    sid       = "XRayOnlyAcceptsAllResources"
    actions   = ["xray:PutTelemetryRecords", "xray:PutTraceSegments"]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "boundary" {
  name        = "evergreen-boundary"
  description = "The most that any role created by the pipeline can ever do."
  policy      = data.aws_iam_policy_document.boundary.json
}
