provider "aws" {
  region                      = "us-east-1"
  access_key                  = "none"
  secret_key                  = "none"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
}

provider "aws" {
  alias                       = "untagged"
  region                      = "us-east-1"
  access_key                  = "none"
  secret_key                  = "none"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
}

override_data {
  target = data.aws_kms_key.data
  values = {
    arn = "arn:aws:kms:us-east-1:123456789012:key/mock"
  }
}

override_resource {
  target = aws_sfn_state_machine.late_payments
}

variables {
  account_id         = "123456789012"
  environment        = "pr-12"
  environment_type   = "preview"
  artifacts          = "./tests/fixtures"
  release            = "abc123"
  log_retention_days = 3
}

run "every_role_can_only_do_its_own_work" {
  command = plan

  assert {
    condition = {
      for role, policy in {
        api           = data.aws_iam_policy_document.api.json
        assistant     = data.aws_iam_policy_document.assistant.json
        canary        = data.aws_iam_policy_document.canary.json
        cleanup       = data.aws_iam_policy_document.cleanup.json
        collector     = data.aws_iam_policy_document.collector.json
        late_payments = data.aws_iam_policy_document.late_payments.json
        notifier      = data.aws_iam_policy_document.notifier.json
        processor     = data.aws_iam_policy_document.processor.json
        publisher     = data.aws_iam_policy_document.publisher.json
        reconciler    = data.aws_iam_policy_document.reconciler.json
        refunder      = data.aws_iam_policy_document.refunder.json
        reminder      = data.aws_iam_policy_document.save_steps.json
        reporter      = data.aws_iam_policy_document.reporter.json
        timer         = data.aws_iam_policy_document.timer.json
        wake_ups      = data.aws_iam_policy_document.wake_ups.json
        watcher       = data.aws_iam_policy_document.watcher.json
        webhook       = data.aws_iam_policy_document.webhook.json
      } : role => sort(distinct(flatten([for statement in jsondecode(policy).Statement : statement.Action])))
      } == {
      api = tolist([
        "cognito-idp:AdminAddUserToGroup",
        "cognito-idp:AdminCreateUser",
        "cognito-idp:AdminInitiateAuth",
        "cognito-idp:AdminSetUserPassword",
        "dynamodb:BatchGetItem",
        "dynamodb:DeleteItem",
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:Query",
        "dynamodb:UpdateItem",
        "kms:Decrypt",
        "kms:GenerateDataKey",
        "sqs:DeleteMessage",
        "sqs:GetQueueAttributes",
        "sqs:ListMessageMoveTasks",
        "sqs:ReceiveMessage",
        "sqs:SendMessage",
        "sqs:StartMessageMoveTask",
        "ssm:GetParameter",
        "states:DescribeExecution",
      ])
      assistant = tolist([
        "bedrock:InvokeGuardrailChecks",
        "bedrock:InvokeModel",
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:Query",
        "dynamodb:UpdateItem",
        "kms:Decrypt",
        "sqs:ChangeMessageVisibility",
        "sqs:DeleteMessage",
        "sqs:GetQueueAttributes",
        "sqs:ReceiveMessage",
      ])
      canary    = tolist(["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "kms:Decrypt", "ssm:GetParameter"])
      cleanup   = tolist(["cognito-idp:AdminDeleteUser", "cognito-idp:ListUsers", "kms:Decrypt", "ssm:GetParameter"])
      collector = tolist(["kms:Decrypt", "kms:GenerateDataKey", "sqs:SendMessage", "ssm:GetParameter"])
      late_payments = tolist([
        "kms:Decrypt",
        "kms:GenerateDataKey",
        "lambda:InvokeFunction",
        "logs:CreateLogDelivery",
        "logs:DeleteLogDelivery",
        "logs:DescribeLogGroups",
        "logs:DescribeResourcePolicies",
        "logs:GetLogDelivery",
        "logs:ListLogDeliveries",
        "logs:PutResourcePolicy",
        "logs:UpdateLogDelivery",
        "xray:GetSamplingRules",
        "xray:GetSamplingTargets",
        "xray:PutTelemetryRecords",
        "xray:PutTraceSegments",
      ])
      notifier = tolist(["dynamodb:PutItem", "dynamodb:Query", "kms:Decrypt", "kms:GenerateDataKey", "sqs:SendMessage"])
      processor = tolist([
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:Query",
        "dynamodb:UpdateItem",
        "kms:Decrypt",
        "kms:GenerateDataKey",
        "sqs:ChangeMessageVisibility",
        "sqs:DeleteMessage",
        "sqs:GetQueueAttributes",
        "sqs:ReceiveMessage",
        "sqs:SendMessage",
        "ssm:GetParameter",
      ])
      publisher = tolist([
        "dynamodb:DescribeStream",
        "dynamodb:GetRecords",
        "dynamodb:GetShardIterator",
        "dynamodb:ListStreams",
        "events:PutEvents",
        "kms:Decrypt",
        "kms:GenerateDataKey",
        "sqs:SendMessage",
      ])
      reconciler = tolist(["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Query", "kms:Decrypt", "ssm:GetParameter"])
      refunder = tolist([
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:Query",
        "kms:Decrypt",
        "kms:GenerateDataKey",
        "sqs:SendMessage",
        "ssm:GetParameter",
      ])
      reminder = tolist(["dynamodb:PutItem", "dynamodb:Query", "kms:Decrypt"])
      reporter = tolist(["cloudwatch:GetMetricStatistics", "dynamodb:PutItem", "kms:Decrypt"])
      timer = tolist([
        "dynamodb:PutItem",
        "dynamodb:Query",
        "dynamodb:UpdateItem",
        "iam:PassRole",
        "kms:Decrypt",
        "scheduler:CreateSchedule",
        "states:SendTaskSuccess",
      ])
      wake_ups = tolist(["kms:Decrypt", "kms:GenerateDataKey", "lambda:InvokeFunction", "sqs:SendMessage"])
      watcher = tolist([
        "dynamodb:Query",
        "dynamodb:UpdateItem",
        "kms:Decrypt",
        "kms:GenerateDataKey",
        "sqs:SendMessage",
        "states:SendTaskSuccess",
        "states:StartExecution",
      ])
      webhook = tolist(["dynamodb:UpdateItem", "kms:Decrypt", "kms:GenerateDataKey", "sqs:SendMessage", "ssm:GetParameter"])
    }
    error_message = "A role got something that its function doesn't need, or lost something that it does."
  }

  assert {
    condition = toset(flatten([
      for policy in [
        data.aws_iam_policy_document.api.json,
        data.aws_iam_policy_document.assistant.json,
        data.aws_iam_policy_document.canary.json,
        data.aws_iam_policy_document.cleanup.json,
        data.aws_iam_policy_document.collector.json,
        data.aws_iam_policy_document.late_payments.json,
        data.aws_iam_policy_document.notifier.json,
        data.aws_iam_policy_document.processor.json,
        data.aws_iam_policy_document.publisher.json,
        data.aws_iam_policy_document.reconciler.json,
        data.aws_iam_policy_document.refunder.json,
        data.aws_iam_policy_document.reporter.json,
        data.aws_iam_policy_document.save_steps.json,
        data.aws_iam_policy_document.timer.json,
        data.aws_iam_policy_document.wake_ups.json,
        data.aws_iam_policy_document.watcher.json,
        data.aws_iam_policy_document.webhook.json,
        ] : [
        for statement in jsondecode(policy).Statement : [
          for resource in flatten([statement.Resource]) : "${statement.Sid} ${resource}" if strcontains(resource, "*")
        ]
      ]
      ])) == toset([
      "ContinuingAStepOnlyAcceptsAllResources *",
      "ListingStreamsOnlyAcceptsAllResources *",
      "ReadTheStream arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app/stream/*",
      "ReadingMetricsOnlyAcceptsAllResources *",
      "ScheduleWakeUps arn:aws:scheduler:us-east-1:123456789012:schedule/evergreen-pr-12-wake-ups/*",
      "SeeWhetherWorkflowsAreRunning arn:aws:states:us-east-1:123456789012:execution:evergreen-pr-12-late-payments:*",
      "SendingLogsOnlyAcceptsAllResources *",
      "TheAttackCheckOnlyAcceptsAllResources *",
      "UserPoolsHaveRandomIdsSoTheTagDecides arn:aws:cognito-idp:us-east-1:123456789012:userpool/*",
      "XRayOnlyAcceptsAllResources *",
    ])
    error_message = "Every other statement has to name its exact resources."
  }
}

run "roles_only_use_the_key_through_a_service" {
  command = plan

  assert {
    condition = alltrue(flatten([
      for policy in [
        data.aws_iam_policy_document.api.json,
        data.aws_iam_policy_document.assistant.json,
        data.aws_iam_policy_document.canary.json,
        data.aws_iam_policy_document.cleanup.json,
        data.aws_iam_policy_document.collector.json,
        data.aws_iam_policy_document.notifier.json,
        data.aws_iam_policy_document.processor.json,
        data.aws_iam_policy_document.publisher.json,
        data.aws_iam_policy_document.reconciler.json,
        data.aws_iam_policy_document.refunder.json,
        data.aws_iam_policy_document.reporter.json,
        data.aws_iam_policy_document.save_steps.json,
        data.aws_iam_policy_document.timer.json,
        data.aws_iam_policy_document.wake_ups.json,
        data.aws_iam_policy_document.watcher.json,
        data.aws_iam_policy_document.webhook.json,
        ] : [
        for statement in jsondecode(policy).Statement :
        can(statement.Condition.StringEquals["kms:ViaService"]) if contains(flatten([statement.Action]), "kms:Decrypt")
      ]
    ]))
    error_message = "Every permission for the key needs the condition kms:ViaService."
  }
}

run "the_processor_only_sends_to_the_dead_letter_queue" {
  command = plan

  assert {
    condition = flatten([
      for statement in jsondecode(data.aws_iam_policy_document.processor.json).Statement : statement.Resource
      if contains(flatten([statement.Action]), "sqs:SendMessage")
    ]) == ["arn:aws:sqs:us-east-1:123456789012:evergreen-pr-12-events-dead-letters.fifo"]
    error_message = "The processor can't put new events into the queue."
  }
}

run "the_publisher_only_sends_billing_events" {
  command = plan

  assert {
    condition = one([
      for statement in jsondecode(data.aws_iam_policy_document.publisher.json).Statement : statement.Condition
      if statement.Action == "events:PutEvents"
      ]) == {
      "ForAllValues:StringEquals" = { "events:detail-type" = "Billing event applied", "events:source" = "evergreen.billing" }
      Null                        = { "events:detail-type" = "false", "events:source" = "false" }
    }
    error_message = "The publisher can't send events with another source or type."
  }
}

run "roles_only_reach_users_of_their_own_environment" {
  command = plan

  assert {
    condition = alltrue(flatten([
      for policy in [data.aws_iam_policy_document.api.json, data.aws_iam_policy_document.cleanup.json] : [
        for statement in jsondecode(policy).Statement :
        statement.Condition == { StringEquals = { "aws:ResourceTag/Environment" = "pr-12" } }
        if anytrue([for action in flatten([statement.Action]) : startswith(action, "cognito-idp:")])
      ]
    ]))
    error_message = "Every statement about users has to check the tag of the user pool."
  }
}

run "the_reporter_of_staging_sees_every_alarm" {
  command = plan

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition = one([
      for statement in jsondecode(data.aws_iam_policy_document.reporter.json).Statement : sort(statement.Resource)
      if statement.Action == "cloudwatch:DescribeAlarms"
    ]) == sort([for name in local.alarms : "arn:aws:cloudwatch:us-east-1:123456789012:alarm:${name}"])
    error_message = "The page shows all alarms, so the reporter has to be allowed to read each of them."
  }
}

run "every_policy_is_small_enough_for_aws" {
  command = plan

  assert {
    condition = alltrue([
      for policy in [
        data.aws_iam_policy_document.api,
        data.aws_iam_policy_document.assistant,
        data.aws_iam_policy_document.processor,
        data.aws_iam_policy_document.reconciler,
        data.aws_iam_policy_document.refunder,
        data.aws_iam_policy_document.timer,
      ] : length(policy.minified_json) <= 9500
    ])
    error_message = "The inline policies of a role can have 10,240 characters together, and every function also gets the statements for its logs."
  }
}

run "every_role_only_reaches_its_own_rows" {
  command = plan

  assert {
    condition = {
      for role, policy in {
        api        = data.aws_iam_policy_document.api.json
        assistant  = data.aws_iam_policy_document.assistant.json
        canary     = data.aws_iam_policy_document.canary.json
        notifier   = data.aws_iam_policy_document.notifier.json
        processor  = data.aws_iam_policy_document.processor.json
        reconciler = data.aws_iam_policy_document.reconciler.json
        refunder   = data.aws_iam_policy_document.refunder.json
        reminder   = data.aws_iam_policy_document.save_steps.json
        reporter   = data.aws_iam_policy_document.reporter.json
        timer      = data.aws_iam_policy_document.timer.json
        watcher    = data.aws_iam_policy_document.watcher.json
        webhook    = data.aws_iam_policy_document.webhook.json
        } : role => sort(flatten([
          for statement in jsondecode(policy).Statement : [
            for pair in setproduct(
              flatten([statement.Action]),
              flatten([try(statement.Condition["ForAllValues:StringLike"]["dynamodb:LeadingKeys"], statement.Resource)]),
            ) : join(" ", pair)
          ] if anytrue([for action in flatten([statement.Action]) : startswith(action, "dynamodb:")])
      ]))
      } == {
      api = tolist([
        "dynamodb:BatchGetItem CUSTOMER#*",
        "dynamodb:DeleteItem arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-idempotency",
        "dynamodb:GetItem CHANGE#*",
        "dynamodb:GetItem CUSTOMER#*",
        "dynamodb:GetItem HEALTH",
        "dynamodb:GetItem RECONCILIATION",
        "dynamodb:GetItem STRIPE#*",
        "dynamodb:GetItem arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-idempotency",
        "dynamodb:PutItem CHANGE#*",
        "dynamodb:PutItem CUSTOMER#*",
        "dynamodb:PutItem OUTBOX#*",
        "dynamodb:PutItem STRIPE#*",
        "dynamodb:PutItem arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-idempotency",
        "dynamodb:Query CUSTOMER#*",
        "dynamodb:Query HEALTH",
        "dynamodb:Query RECONCILIATION",
        "dynamodb:Query WAIT#*",
        "dynamodb:Query arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app/index/lists",
        "dynamodb:UpdateItem CHANGE#*",
        "dynamodb:UpdateItem CUSTOMER#*",
        "dynamodb:UpdateItem LIMIT#ASSISTANT#*",
        "dynamodb:UpdateItem LIMIT#DEMO#*",
        "dynamodb:UpdateItem arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-idempotency",
      ])
      assistant = tolist([
        "dynamodb:GetItem CUSTOMER#*",
        "dynamodb:PutItem CUSTOMER#*",
        "dynamodb:PutItem OUTBOX#*",
        "dynamodb:Query CUSTOMER#*",
        "dynamodb:UpdateItem CUSTOMER#*",
        "dynamodb:UpdateItem LIMIT#ASSISTANT#*",
      ])
      canary   = tolist(["dynamodb:GetItem CANARY", "dynamodb:PutItem CANARY", "dynamodb:UpdateItem CANARY"])
      notifier = tolist(["dynamodb:PutItem CUSTOMER#*", "dynamodb:PutItem OUTBOX#*", "dynamodb:Query CUSTOMER#*"])
      processor = tolist([
        "dynamodb:GetItem EVENT#*",
        "dynamodb:GetItem STRIPE#*",
        "dynamodb:PutItem CUSTOMER#*",
        "dynamodb:PutItem OUTBOX#*",
        "dynamodb:Query CUSTOMER#*",
        "dynamodb:UpdateItem CUSTOMER#*",
        "dynamodb:UpdateItem EVENT#*",
      ])
      reconciler = tolist([
        "dynamodb:GetItem CUSTOMER#*",
        "dynamodb:GetItem STRIPE#*",
        "dynamodb:PutItem CUSTOMER#*",
        "dynamodb:PutItem OUTBOX#*",
        "dynamodb:PutItem RECONCILIATION",
        "dynamodb:PutItem STRIPE#*",
        "dynamodb:Query CUSTOMER#*",
        "dynamodb:Query CUSTOMERS",
      ])
      refunder = tolist(["dynamodb:GetItem CUSTOMER#*", "dynamodb:PutItem CUSTOMER#*", "dynamodb:Query CUSTOMER#*"])
      reminder = tolist(["dynamodb:PutItem CUSTOMER#*", "dynamodb:PutItem OUTBOX#*", "dynamodb:Query CUSTOMER#*"])
      reporter = tolist(["dynamodb:PutItem HEALTH"])
      timer    = tolist(["dynamodb:PutItem WAIT#*", "dynamodb:Query CUSTOMER#*", "dynamodb:UpdateItem WAIT#*"])
      watcher  = tolist(["dynamodb:Query CUSTOMER#*", "dynamodb:Query WAIT#*", "dynamodb:UpdateItem WAIT#*"])
      webhook  = tolist(["dynamodb:UpdateItem EVENT#*"])
    }
    error_message = "Every permission on the table has to name the rows it is for."
  }

  assert {
    condition = alltrue(flatten([
      for policy in [
        data.aws_iam_policy_document.api.json,
        data.aws_iam_policy_document.assistant.json,
        data.aws_iam_policy_document.canary.json,
        data.aws_iam_policy_document.processor.json,
        data.aws_iam_policy_document.reconciler.json,
        data.aws_iam_policy_document.refunder.json,
        data.aws_iam_policy_document.reporter.json,
        data.aws_iam_policy_document.save_steps.json,
        data.aws_iam_policy_document.timer.json,
        data.aws_iam_policy_document.watcher.json,
        data.aws_iam_policy_document.webhook.json,
        ] : [
        for statement in jsondecode(policy).Statement :
        statement.Condition.Null == { "dynamodb:LeadingKeys" = "false" }
        if can(statement.Condition["ForAllValues:StringLike"]["dynamodb:LeadingKeys"])
      ]
    ]))
    error_message = "A request without a row would otherwise pass the check."
  }

  assert {
    condition = alltrue(flatten([
      for policy in [
        data.aws_iam_policy_document.api.json,
        data.aws_iam_policy_document.assistant.json,
        data.aws_iam_policy_document.processor.json,
        data.aws_iam_policy_document.reconciler.json,
        data.aws_iam_policy_document.refunder.json,
        data.aws_iam_policy_document.save_steps.json,
        ] : [
        for statement in jsondecode(policy).Statement :
        statement.Condition["ForAnyValue:StringEquals"]["dynamodb:EnclosingOperation"] == "TransactWriteItems"
        if length(setintersection(flatten([statement.Action]), ["dynamodb:PutItem", "dynamodb:UpdateItem"])) > 0 &&
        contains(flatten([try(statement.Condition["ForAllValues:StringLike"]["dynamodb:LeadingKeys"], [])]), "CUSTOMER#*")
      ]
    ]))
    error_message = "Rows of a customer can only be written in a transaction."
  }

  assert {
    condition = [
      for statement in jsondecode(data.aws_iam_policy_document.api.json).Statement : {
        attributes = sort(statement.Condition["ForAllValues:StringEquals"]["dynamodb:Attributes"])
        select     = statement.Condition.StringEquals["dynamodb:Select"]
      } if try(statement.Condition["ForAllValues:StringLike"]["dynamodb:LeadingKeys"], "") == "WAIT#*"
    ] == [{ attributes = tolist(["pk", "sk", "step"]), select = "SPECIFIC_ATTRIBUTES" }]
    error_message = "The API can't read the tokens of the workflows."
  }
}

run "the_queue_for_failures_only_takes_events_of_our_rules" {
  command = plan

  assert {
    condition = [
      for statement in jsondecode(data.aws_iam_policy_document.failures.json).Statement : {
        action    = statement.Action
        resource  = statement.Resource
        principal = statement.Principal
        condition = statement.Condition
      }
      ] == [{
        action    = "sqs:SendMessage"
        resource  = "arn:aws:sqs:us-east-1:123456789012:evergreen-pr-12-failures"
        principal = { Service = "events.amazonaws.com" }
        condition = {
          ArnEquals = {
            "aws:SourceArn" = [
              "arn:aws:events:us-east-1:123456789012:rule/evergreen-pr-12-billing/evergreen-pr-12-collector",
              "arn:aws:events:us-east-1:123456789012:rule/evergreen-pr-12-billing/evergreen-pr-12-notifier",
              "arn:aws:events:us-east-1:123456789012:rule/evergreen-pr-12-billing/evergreen-pr-12-refunder",
              "arn:aws:events:us-east-1:123456789012:rule/evergreen-pr-12-billing/evergreen-pr-12-watcher",
              "arn:aws:events:us-east-1:123456789012:rule/evergreen-pr-12-late-payments-failed",
            ]
          }
        }
    }]
    error_message = "A rule of another environment or account can't write into the queue."
  }

  assert {
    condition = alltrue([
      for queue in [aws_sqs_queue.failures, aws_sqs_queue.unpublished] :
      jsondecode(queue.redrive_allow_policy) == { redrivePermission = "denyAll" }
    ])
    error_message = "By default, every queue of the account can put its failed messages into these two."
  }
}

run "only_the_service_can_use_each_role" {
  command = plan

  assert {
    condition = {
      for role, policy in {
        late_payments = data.aws_iam_policy_document.late_payments_trust.json
        wake_ups      = data.aws_iam_policy_document.wake_ups_trust.json
      } : role => [jsondecode(policy).Statement[0].Principal.Service, jsondecode(policy).Statement[0].Condition]
      } == {
      late_payments = ["states.amazonaws.com", {
        StringEquals = { "aws:SourceAccount" = "123456789012" }
        ArnEquals    = { "aws:SourceArn" = "arn:aws:states:us-east-1:123456789012:stateMachine:evergreen-pr-12-late-payments" }
      }]
      wake_ups = ["scheduler.amazonaws.com", {
        StringEquals = { "aws:SourceAccount" = "123456789012" }
        ArnEquals    = { "aws:SourceArn" = "arn:aws:scheduler:us-east-1:123456789012:schedule-group/evergreen-pr-12-wake-ups" }
      }]
    }
    error_message = "A workflow or a schedule of another environment can't borrow the role."
  }

  assert {
    condition = alltrue([
      for role in [aws_iam_role.late_payments, aws_iam_role.wake_ups] :
      role.permissions_boundary == "arn:aws:iam::123456789012:policy/evergreen-boundary-preview"
    ])
    error_message = "Every role needs the permissions boundary."
  }
}
