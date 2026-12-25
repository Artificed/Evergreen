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

run "only_these_statements_use_a_wildcard" {
  command = plan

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
        data.aws_iam_policy_document.reminder.json,
        data.aws_iam_policy_document.reporter.json,
        data.aws_iam_policy_document.timer.json,
        data.aws_iam_policy_document.watcher.json,
        data.aws_iam_policy_document.webhook.json,
        ] : [
        for statement in jsondecode(policy).Statement : [
          for resource in flatten([statement.Resource]) : "${statement.Sid} ${resource}" if strcontains(resource, "*")
        ]
      ]
      ])) == toset([
      "CheckForAttacks *",
      "ContinueWorkflows *",
      "DeleteUsers arn:aws:cognito-idp:us-east-1:123456789012:userpool/*",
      "DeliverLogs *",
      "DescribeWorkflows arn:aws:states:us-east-1:123456789012:execution:evergreen-pr-12-late-payments:*",
      "ListStreams *",
      "ManageUsers arn:aws:cognito-idp:us-east-1:123456789012:userpool/*",
      "ReadMetrics *",
      "ReadTheStream arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app/stream/*",
      "SendTraces *",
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
        data.aws_iam_policy_document.reminder.json,
        data.aws_iam_policy_document.reporter.json,
        data.aws_iam_policy_document.timer.json,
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

run "the_reporter_can_read_every_alarm" {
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
    error_message = "The reporter needs the permission to read every alarm."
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
    condition = alltrue(flatten([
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
        data.aws_iam_policy_document.reminder.json,
        data.aws_iam_policy_document.reporter.json,
        data.aws_iam_policy_document.timer.json,
        data.aws_iam_policy_document.watcher.json,
        data.aws_iam_policy_document.webhook.json,
        ] : [
        for statement in jsondecode(policy).Statement :
        can(statement.Condition["ForAllValues:StringLike"]["dynamodb:LeadingKeys"]) &&
        try(statement.Condition.Null["dynamodb:LeadingKeys"], "") == "false"
        if can(statement.Condition["ForAllValues:StringLike"]["dynamodb:LeadingKeys"]) ||
        contains(flatten([statement.Resource]), "arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app")
      ]
    ]))
    error_message = "Every statement on the table has to name its rows and needs the Null condition, otherwise a request without a row passes."
  }

  assert {
    condition = alltrue(flatten([
      for policy in [
        data.aws_iam_policy_document.api.json,
        data.aws_iam_policy_document.assistant.json,
        data.aws_iam_policy_document.canary.json,
        data.aws_iam_policy_document.notifier.json,
        data.aws_iam_policy_document.processor.json,
        data.aws_iam_policy_document.reconciler.json,
        data.aws_iam_policy_document.refunder.json,
        data.aws_iam_policy_document.reminder.json,
        data.aws_iam_policy_document.reporter.json,
        data.aws_iam_policy_document.timer.json,
        data.aws_iam_policy_document.watcher.json,
        data.aws_iam_policy_document.webhook.json,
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
    condition = toset(flatten([
      for policy in [
        data.aws_iam_policy_document.api.json,
        data.aws_iam_policy_document.assistant.json,
        data.aws_iam_policy_document.canary.json,
        data.aws_iam_policy_document.notifier.json,
        data.aws_iam_policy_document.processor.json,
        data.aws_iam_policy_document.reconciler.json,
        data.aws_iam_policy_document.refunder.json,
        data.aws_iam_policy_document.reminder.json,
        data.aws_iam_policy_document.reporter.json,
        data.aws_iam_policy_document.timer.json,
        data.aws_iam_policy_document.watcher.json,
        data.aws_iam_policy_document.webhook.json,
        ] : [
        for statement in jsondecode(policy).Statement : "${statement.Sid} ${statement.Resource}"
        if can(statement.Condition["ForAllValues:StringLike"]["dynamodb:LeadingKeys"]) &&
        statement.Resource != "arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app"
      ]
    ])) == toset(["ListCustomers arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app/index/lists"])
    error_message = "Every other statement about rows has to name the table."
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

run "roles_only_read_secrets_that_they_can_decrypt" {
  command = plan

  assert {
    condition = alltrue([
      for policy in [
        data.aws_iam_policy_document.api.json,
        data.aws_iam_policy_document.canary.json,
        data.aws_iam_policy_document.cleanup.json,
        data.aws_iam_policy_document.collector.json,
        data.aws_iam_policy_document.processor.json,
        data.aws_iam_policy_document.reconciler.json,
        data.aws_iam_policy_document.refunder.json,
        data.aws_iam_policy_document.webhook.json,
        ] : toset(flatten([
          for statement in jsondecode(policy).Statement : statement.Resource if statement.Action == "ssm:GetParameter"
          ])) == toset(flatten([
          for statement in jsondecode(policy).Statement : try(statement.Condition.StringEquals["kms:EncryptionContext:PARAMETER_ARN"], [])
      ]))
    ])
    error_message = "Every role can only read the secrets that it can decrypt."
  }
}

run "only_rules_of_the_environment_can_use_the_failure_queue" {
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
    error_message = "Only the rules of this environment can send messages to the queue."
  }

  assert {
    condition = alltrue([
      for queue in [aws_sqs_queue.failures, aws_sqs_queue.unpublished] :
      jsondecode(queue.redrive_allow_policy) == { redrivePermission = "denyAll" }
    ])
    error_message = "No other queue can use these two as its dead-letter queue."
  }
}

run "only_the_workflow_can_use_its_role" {
  command = plan

  assert {
    condition = [
      for statement in jsondecode(data.aws_iam_policy_document.late_payments_trust.json).Statement : [statement.Principal.Service, statement.Condition]
      ] == [
      ["states.amazonaws.com", {
        StringEquals = { "aws:SourceAccount" = "123456789012" }
        ArnEquals    = { "aws:SourceArn" = "arn:aws:states:us-east-1:123456789012:stateMachine:evergreen-pr-12-late-payments" }
      }]
    ]
    error_message = "Only the workflow of this environment can use the role."
  }

  assert {
    condition     = aws_iam_role.late_payments.permissions_boundary == "arn:aws:iam::123456789012:policy/evergreen-boundary-preview"
    error_message = "The role needs the permissions boundary."
  }
}
