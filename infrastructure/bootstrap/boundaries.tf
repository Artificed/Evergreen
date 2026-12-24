data "aws_iam_policy_document" "environment_boundary" {
  for_each = var.environments

  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:${local.regional}:log-group:/aws/lambda/${local.name_patterns[each.key]}"]
  }

  statement {
    sid = "TheseOnlyAcceptAllResources"
    actions = [
      "bedrock:InvokeGuardrailChecks",
      "cloudwatch:GetMetricStatistics",
      "dynamodb:ListStreams",
      "logs:CreateLogDelivery",
      "logs:DeleteLogDelivery",
      "logs:DescribeLogGroups",
      "logs:DescribeResourcePolicies",
      "logs:GetLogDelivery",
      "logs:ListLogDeliveries",
      "logs:PutResourcePolicy",
      "logs:UpdateLogDelivery",
      "states:SendTaskSuccess",
      "xray:GetSamplingRules",
      "xray:GetSamplingTargets",
      "xray:PutTelemetryRecords",
      "xray:PutTraceSegments",
    ]
    resources = ["*"]
  }

  statement {
    sid       = "UseTables"
    actions   = ["dynamodb:BatchGetItem", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Query", "dynamodb:UpdateItem"]
    resources = ["arn:aws:dynamodb:${local.regional}:table/${local.name_patterns[each.key]}"]
  }

  statement {
    sid       = "ForgetAnswers"
    actions   = ["dynamodb:DeleteItem"]
    resources = ["arn:aws:dynamodb:${local.regional}:table/${local.name_patterns[each.key]}idempotency"]
  }

  statement {
    sid       = "ReadStreams"
    actions   = ["dynamodb:DescribeStream", "dynamodb:GetRecords", "dynamodb:GetShardIterator"]
    resources = ["arn:aws:dynamodb:${local.regional}:table/${local.name_patterns[each.key]}/stream/*"]
  }

  statement {
    sid = "UseQueues"
    actions = [
      "sqs:ChangeMessageVisibility",
      "sqs:DeleteMessage",
      "sqs:GetQueueAttributes",
      "sqs:ListMessageMoveTasks",
      "sqs:ReceiveMessage",
      "sqs:SendMessage",
      "sqs:StartMessageMoveTask",
    ]
    resources = ["arn:aws:sqs:${local.regional}:${local.name_patterns[each.key]}"]
  }

  statement {
    sid       = "AskTheModel"
    actions   = ["bedrock:InvokeModel"]
    resources = [local.assistant_model_arn]
  }

  statement {
    sid       = "PublishEvents"
    actions   = ["events:PutEvents"]
    resources = ["arn:aws:events:${local.regional}:event-bus/${local.name_patterns[each.key]}"]
  }

  statement {
    sid     = "StartFunctions"
    actions = ["lambda:InvokeFunction"]
    resources = [
      for name in concat(
        ["cleanup", "reminder", "timer", "watcher"],
        ["canary:live", "cleanup:live", "reconciler:live", "reminder:live", "reporter:live", "timer:live", "watcher:live"],
      ) : "arn:aws:lambda:${local.regional}:function:${local.name_patterns[each.key]}${name}"
    ]
  }

  statement {
    sid       = "ShiftTrafficToANewVersion"
    actions   = ["lambda:GetAlias", "lambda:GetProvisionedConcurrencyConfig", "lambda:UpdateAlias"]
    resources = ["arn:aws:lambda:${local.regional}:function:${local.name_patterns[each.key]}"]
  }

  statement {
    sid       = "CodeDeployAsksForEveryAlarm"
    actions   = ["cloudwatch:DescribeAlarms"]
    resources = ["arn:aws:cloudwatch:${local.regional}:alarm:*"]
  }

  statement {
    sid       = "StartWorkflows"
    actions   = ["states:StartExecution"]
    resources = ["arn:aws:states:${local.regional}:stateMachine:${local.name_patterns[each.key]}late-payments"]
  }

  statement {
    sid       = "LookAtWorkflows"
    actions   = ["states:DescribeExecution"]
    resources = ["arn:aws:states:${local.regional}:execution:${local.name_patterns[each.key]}late-payments:*"]
  }

  statement {
    sid       = "ScheduleWakeUps"
    actions   = ["scheduler:CreateSchedule"]
    resources = ["arn:aws:scheduler:${local.regional}:schedule/${local.name_patterns[each.key]}wake-ups/*"]
  }

  statement {
    sid       = "GiveTheRoleToWakeUps"
    actions   = ["iam:PassRole"]
    resources = ["arn:aws:iam::${var.account_id}:role/${local.name_patterns[each.key]}wake-ups"]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["scheduler.amazonaws.com"]
    }
  }

  statement {
    sid = "UserPoolsHaveRandomIdsSoTheTagDecides"
    actions = [
      "cognito-idp:AdminAddUserToGroup",
      "cognito-idp:AdminCreateUser",
      "cognito-idp:AdminDeleteUser",
      "cognito-idp:AdminInitiateAuth",
      "cognito-idp:AdminSetUserPassword",
      "cognito-idp:ListUsers",
    ]
    resources = [local.user_pools]

    condition {
      test     = "StringLike"
      variable = "aws:ResourceTag/Environment"
      values   = [local.environment_tags[each.key]]
    }
  }

  statement {
    sid       = "ReadSecrets"
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${local.regional}:parameter/evergreen/${each.key}/*"]
  }

  dynamic "statement" {
    for_each = each.key == "preview" ? [local.faults_bucket_arn] : []

    content {
      sid       = "ReadFaults"
      actions   = ["s3:GetObject", "s3:ListBucket"]
      resources = [statement.value, "${statement.value}/*"]
    }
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

  statement {
    sid       = "EncryptWorkflows"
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
    sid       = "EncryptLogsOfWorkflowsOnTheirWay"
    actions   = ["kms:GenerateDataKey"]
    resources = ["arn:aws:kms:${local.regional}:key/*"]

    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "kms:ResourceAliases"
      values   = [local.key_aliases[local.groups[each.key]]]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:SourceArn"
      values   = ["arn:aws:logs:${local.regional}:*"]
    }
  }
}

resource "aws_iam_policy" "environment_boundary" {
  for_each = var.environments

  name        = "evergreen-boundary-${each.key}"
  description = "The most that any role of ${each.key} can ever do."
  policy      = data.aws_iam_policy_document.environment_boundary[each.key].json
}
