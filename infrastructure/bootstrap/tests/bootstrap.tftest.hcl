mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{}"
    }
  }

  mock_resource "aws_iam_policy" {
    defaults = {
      arn = "arn:aws:iam::123456789012:policy/mock"
    }
  }

  mock_resource "aws_kms_key" {
    defaults = {
      arn    = "arn:aws:kms:us-east-1:123456789012:key/mock"
      key_id = "mock"
    }
  }

  mock_resource "aws_kms_alias" {
    defaults = {
      arn = "arn:aws:kms:us-east-1:123456789012:alias/mock"
    }
  }

  mock_resource "aws_sns_topic" {
    defaults = {
      arn = "arn:aws:sns:us-east-1:123456789012:mock"
    }
  }
}

variables {
  account_id        = "123456789012"
  environments      = ["preview", "staging", "production"]
  github_repository = "owner@7/evergreen@42"
  budget_email      = "owner@example.com"
}

run "only_this_repository_can_deploy" {
  command = apply

  assert {
    condition = alltrue([
      for environment, trust in data.aws_iam_policy_document.deploy_trust : contains([
        for condition in trust.statement[0].condition :
        "${condition.test} ${condition.variable} ${one(condition.values)}"
      ], "StringEquals token.actions.githubusercontent.com:sub repo:owner@7/evergreen@42:environment:${environment}")
    ])
    error_message = "Every deploy role has to check the exact repository and environment."
  }
}

run "staging_and_production_only_deploy_from_main" {
  command = apply

  assert {
    condition = alltrue([
      for environment in ["staging", "production"] : contains([
        for condition in data.aws_iam_policy_document.deploy_trust[environment].statement[0].condition :
        "${condition.variable} ${one(condition.values)}"
      ], "token.actions.githubusercontent.com:ref refs/heads/main")
    ])
    error_message = "A branch can't be allowed to deploy to staging or production."
  }
}

run "roles_can_only_be_changed_inside_the_boundary" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for policy in data.aws_iam_policy_document.deploy : [
        for statement in policy.statement :
        length(statement.condition) == 1 && one(statement.condition[*].variable) == "iam:PermissionsBoundary"
        if length(setintersection(statement.actions, ["iam:CreateRole", "iam:PutRolePolicy", "iam:PutRolePermissionsBoundary", "iam:AttachRolePolicy"])) > 0
      ]
    ]))
    error_message = "Creating a role or its policy has to require the permissions boundary."
  }

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy : environment => flatten([
        for statement in policy.statement : tolist(one(statement.condition).values) if statement.sid == "GrantOnlyInsideTheBoundary"
      ])
      } == {
      preview    = ["arn:aws:iam::123456789012:policy/evergreen-boundary-preview"]
      staging    = ["arn:aws:iam::123456789012:policy/evergreen-boundary-staging"]
      production = ["arn:aws:iam::123456789012:policy/evergreen-boundary-production"]
    }
    error_message = "An environment can only give out its own boundary."
  }
}

run "an_environment_can_only_reach_its_own_resources" {
  command = apply

  assert {
    condition = flatten([
      for environment in ["preview", "production", "staging"] : [
        for statement in concat(
          data.aws_iam_policy_document.deploy[environment].statement,
          data.aws_iam_policy_document.deploy_workflows[environment].statement,
          data.aws_iam_policy_document.deploy_rollouts[environment].statement,
          try(data.aws_iam_policy_document.deploy_monitoring[environment].statement, []),
          try(data.aws_iam_policy_document.deploy_firewall[environment].statement, []),
          data.aws_iam_policy_document.environment_boundary[environment].statement,
        ) : "${environment} ${statement.sid}"
        if anytrue([
          for action in statement.actions : can(regex("^(cloudwatch|codedeploy|cognito-idp|dynamodb|events|iam|lambda|logs|pricingplanmanager|scheduler|sqs|ssm|states|wafv2):", action))
          ]) && !alltrue([
          for resource in statement.resources :
          strcontains(resource, trimsuffix(local.name_patterns[environment], "*")) || strcontains(resource, ":parameter/evergreen/${environment}/")
          ]) && !anytrue([
          for condition in statement.condition : alltrue([
            for value in condition.values :
            value == local.environment_tags[environment] || strcontains(value, trimsuffix(local.name_patterns[environment], "*"))
          ])
        ])
      ]
      ]) == [
      "preview ReadTriggerTags",
      "preview FindingDeletedTriggersOnlyAcceptsAllResources",
      "preview UseTheLayerThatBreaksFunctions",
      "preview ReadUserPoolsWithRandomIds",
      "preview TheseOnlyAcceptAllResources",
      "preview CheckingAWorkflowOnlyAcceptsAllResources",
      "preview UseTheRolloutsThatAwsOffers",
      "preview TheseOnlyAcceptAllResources",
      "preview CodeDeployAsksForEveryAlarm",
      "production ReadTriggerTags",
      "production FindingDeletedTriggersOnlyAcceptsAllResources",
      "production ReadUserPoolsWithRandomIds",
      "production TheseOnlyAcceptAllResources",
      "production CheckingAWorkflowOnlyAcceptsAllResources",
      "production UseTheRolloutsThatAwsOffers",
      "production StoppingARolloutOnlyAcceptsAllResources",
      "production SavedQueriesOnlyAcceptAllResources",
      "production UseTheRulesThatAwsKeepsUpToDate",
      "production PlansOnlyAcceptAllResourcesAndNobodyMayApproveAPaidOne",
      "production CheckingASiteBeforeItsPlanStartsOnlyAcceptsAllResources",
      "production TheseOnlyAcceptAllResources",
      "production CodeDeployAsksForEveryAlarm",
      "staging ReadTriggerTags",
      "staging FindingDeletedTriggersOnlyAcceptsAllResources",
      "staging ReadUserPoolsWithRandomIds",
      "staging TheseOnlyAcceptAllResources",
      "staging CheckingAWorkflowOnlyAcceptsAllResources",
      "staging UseTheRolloutsThatAwsOffers",
      "staging StoppingARolloutOnlyAcceptsAllResources",
      "staging SavedQueriesOnlyAcceptAllResources",
      "staging UseTheRulesThatAwsKeepsUpToDate",
      "staging PlansOnlyAcceptAllResourcesAndNobodyMayApproveAPaidOne",
      "staging CheckingASiteBeforeItsPlanStartsOnlyAcceptsAllResources",
      "staging TheseOnlyAcceptAllResources",
      "staging CodeDeployAsksForEveryAlarm",
    ]
    error_message = "Every other statement has to name the environment in its resources or in a condition."
  }

  assert {
    condition = alltrue([
      for policy in data.aws_iam_policy_document.deploy : toset(flatten([
        for statement in policy.statement : tolist(statement.actions) if contains(statement.resources, "*")
        ])) == toset([
        "access-analyzer:ValidatePolicy",
        "cognito-idp:CreateUserPool",
        "cognito-idp:DescribeUserPoolDomain",
        "lambda:CreateEventSourceMapping",
        "lambda:GetEventSourceMapping",
        "logs:CreateLogDelivery",
        "logs:DeleteLogDelivery",
        "logs:DescribeLogGroups",
        "logs:DescribeResourcePolicies",
        "logs:GetLogDelivery",
        "logs:ListLogDeliveries",
        "logs:PutResourcePolicy",
        "logs:UpdateLogDelivery",
        "tag:GetResources",
      ])
    ])
    error_message = "The pipeline can only use all resources where AWS accepts nothing else."
  }

  assert {
    condition = distinct(flatten([
      for policy in concat(values(data.aws_iam_policy_document.deploy_rollouts), values(data.aws_iam_policy_document.deploy_monitoring)) : [
        for statement in policy.statement : sort(statement.actions) if contains(statement.resources, "*")
      ]
      ])) == tolist([
      "codedeploy:StopDeployment",
      "logs:DeleteQueryDefinition",
      "logs:DescribeQueryDefinitions",
      "logs:PutQueryDefinition",
    ])
    error_message = "AWS has no way to name a saved query or a running rollout, but everything else has a name."
  }

  assert {
    condition = alltrue([
      for policy in data.aws_iam_policy_document.environment_boundary : toset(flatten([
        for statement in policy.statement : tolist(statement.actions) if contains(statement.resources, "*")
        ])) == toset([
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
      ])
    ])
    error_message = "A role can only use all resources where AWS accepts nothing else."
  }
}

run "triggers_only_start_functions_of_the_same_environment" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy : environment => {
        for statement in policy.statement : statement.sid => toset([
          for condition in statement.condition : "${condition.test} ${condition.variable} ${one(condition.values)}"
        ]) if length(setintersection(statement.actions, ["lambda:CreateEventSourceMapping", "lambda:DeleteEventSourceMapping", "lambda:UpdateEventSourceMapping"])) > 0
      }
      } == {
      for environment, name in { preview = "pr-*", staging = "staging", production = "production" } : environment => {
        CreatingTriggersOnlyAcceptsAllResources = toset([
          "ArnLike lambda:FunctionArn arn:aws:lambda:us-east-1:123456789012:function:evergreen-${trimsuffix(name, "-*")}-*",
        ])
        ChangeTriggers = toset([
          "ArnLike lambda:FunctionArn arn:aws:lambda:us-east-1:123456789012:function:evergreen-${trimsuffix(name, "-*")}-*",
          "StringLike aws:ResourceTag/Environment ${name}",
        ])
      }
    }
    error_message = "The ARN of a trigger doesn't say whose it is, so its function and its tag have to."
  }
}

run "a_pull_request_cant_change_dashboards_or_saved_queries" {
  command = apply

  assert {
    condition     = keys(aws_iam_policy.deploy_monitoring) == ["production", "staging"]
    error_message = "Previews have no monitoring, and AWS can't tell whose a saved query is."
  }
}

run "a_deleted_trigger_can_still_be_looked_up" {
  command = apply

  assert {
    condition = alltrue([
      for policy in concat(values(data.aws_iam_policy_document.deploy), [data.aws_iam_policy_document.drift]) : anytrue([
        for statement in policy.statement :
        contains(statement.actions, "lambda:GetEventSourceMapping") && contains(statement.resources, "*")
      ])
    ])
    error_message = "AWS only looks for a deleted trigger in all resources, and a preview can't be removed without it."
  }
}

run "the_tag_says_whose_a_user_pool_is" {
  command = apply

  assert {
    condition = {
      for environment in var.environments : environment => distinct(flatten([
        for statement in concat(
          data.aws_iam_policy_document.deploy[environment].statement,
          data.aws_iam_policy_document.environment_boundary[environment].statement,
          ) : [
          for condition in statement.condition : "${condition.test} ${condition.variable} ${one(condition.values)}"
        ] if anytrue([for action in statement.actions : startswith(action, "cognito-idp:")])
      ]))
      } == {
      for environment, tag in { preview = "pr-*", staging = "staging", production = "production" } : environment => tolist([
        "StringLike aws:RequestTag/Environment ${tag}",
        "StringLike aws:ResourceTag/Environment ${tag}",
        "StringLikeIfExists aws:RequestTag/Environment ${tag}",
        "StringLikeIfExists aws:ResourceTag/Environment ${tag}",
      ])
    }
    error_message = "The ID of a user pool is random, so only its tag can keep the environments apart."
  }

  assert {
    condition = alltrue(flatten([
      for policies in [data.aws_iam_policy_document.deploy, data.aws_iam_policy_document.environment_boundary] : [
        for policy in policies : [
          for statement in policy.statement :
          contains([for condition in statement.condition : condition.test], "StringLike")
          if anytrue([for action in statement.actions : can(regex("^cognito-idp:(Admin|Create|Delete|ListUsers$|Set|Update)", action))])
        ]
      ]
    ]))
    error_message = "Without a condition, every user pool of the account could be changed."
  }
}

run "no_role_can_start_the_api_or_the_webhook" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.environment_boundary : environment => sort(flatten([
        for statement in policy.statement : tolist(statement.resources) if contains(statement.actions, "lambda:InvokeFunction")
      ]))
      } == {
      for environment, prefix in { preview = "evergreen-pr-*", staging = "evergreen-staging-*", production = "evergreen-production-*" } : environment => tolist([
        for name in [
          "canary:live", "cleanup", "cleanup:live", "reconciler:live", "reminder", "reminder:live", "reporter:live",
          "timer", "timer:live", "watcher", "watcher:live",
        ] : "arn:aws:lambda:us-east-1:123456789012:function:${prefix}${name}"
      ])
    }
    error_message = "Only the schedules and the workflow start functions, and these are the ones they start."
  }
}

run "a_function_can_only_give_its_role_to_a_schedule" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.environment_boundary : environment => flatten([
        for statement in policy.statement : concat(tolist(statement.resources), flatten([
          for condition in statement.condition : "${condition.test} ${condition.variable} ${one(condition.values)}"
        ])) if contains(statement.actions, "iam:PassRole")
      ])
      } == {
      for environment, prefix in { preview = "evergreen-pr-*", staging = "evergreen-staging-*", production = "evergreen-production-*" } : environment => [
        "arn:aws:iam::123456789012:role/${prefix}wake-ups",
        "StringEquals iam:PassedToService scheduler.amazonaws.com",
      ]
    }
    error_message = "The timer only needs the one role that starts the watcher later."
  }
}

run "a_schedule_group_can_be_deleted" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy : environment => flatten([
        for statement in policy.statement : sort(statement.resources) if contains(statement.actions, "scheduler:DeleteScheduleGroup")
      ])
      } == {
      preview    = ["arn:aws:scheduler:us-east-1:123456789012:schedule-group/evergreen-pr-*", "arn:aws:scheduler:us-east-1:123456789012:schedule/evergreen-pr-*/*"]
      staging    = ["arn:aws:scheduler:us-east-1:123456789012:schedule-group/evergreen-staging-*", "arn:aws:scheduler:us-east-1:123456789012:schedule/evergreen-staging-*/*"]
      production = ["arn:aws:scheduler:us-east-1:123456789012:schedule-group/evergreen-production-*", "arn:aws:scheduler:us-east-1:123456789012:schedule/evergreen-production-*/*"]
    }
    error_message = "AWS only deletes a group for a role that can delete every schedule in it."
  }
}

run "only_saved_answers_can_be_deleted" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.environment_boundary : environment => flatten([
        for statement in policy.statement : tolist(statement.resources) if contains(statement.actions, "dynamodb:DeleteItem")
      ])
      } == {
      preview    = ["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-*idempotency"]
      staging    = ["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-staging-*idempotency"]
      production = ["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-production-*idempotency"]
    }
    error_message = "A function can't delete customers, events or messages."
  }
}

run "the_drift_check_can_only_read" {
  command = apply

  assert {
    condition = flatten([
      for statement in data.aws_iam_policy_document.drift.statement : [
        for action in statement.actions : action if !can(regex(":(Describe|GET|Get|List)", action))
      ]
    ]) == ["states:ValidateStateMachineDefinition", "kms:Decrypt"]
    error_message = "The nightly check can't change anything, but AWS only shows a workflow to someone who can decrypt it."
  }
}

run "the_key_is_found_by_the_alias_of_the_environment" {
  command = apply

  assert {
    condition = {
      for environment in var.environments : environment => join(" ", distinct(flatten([
        for statement in concat(
          data.aws_iam_policy_document.deploy[environment].statement,
          data.aws_iam_policy_document.deploy_workflows[environment].statement,
          data.aws_iam_policy_document.environment_boundary[environment].statement,
          ) : [
          for condition in statement.condition : tolist(condition.values) if condition.variable == "kms:ResourceAliases"
        ] if anytrue([for action in statement.actions : startswith(action, "kms:")])
      ])))
      } == {
      preview    = "alias/evergreen-nonproduction"
      staging    = "alias/evergreen-nonproduction"
      production = "alias/evergreen-production"
    }
    error_message = "Only production can use the key of production."
  }

  assert {
    condition = alltrue(flatten([
      for policies in [data.aws_iam_policy_document.deploy, data.aws_iam_policy_document.deploy_workflows, data.aws_iam_policy_document.environment_boundary] : [
        for policy in policies : [
          for statement in policy.statement :
          contains(statement.condition[*].variable, "kms:ResourceAliases")
          if anytrue([for action in statement.actions : startswith(action, "kms:")])
        ]
      ]
    ]))
    error_message = "A key permission without the alias would work on every key of the account."
  }
}

run "previews_and_staging_share_one_key" {
  command = apply

  assert {
    condition     = toset(keys(aws_kms_key.data)) == toset(["nonproduction", "production"])
    error_message = "Every key has a monthly price, so there can only be two."
  }
}

run "an_account_without_production_has_one_key" {
  command   = apply
  state_key = "without_production"

  variables {
    environments = ["preview", "staging"]
  }

  assert {
    condition     = keys(aws_kms_key.data) == ["nonproduction"]
    error_message = "Only the keys of the environments in this account are needed."
  }
}

run "a_pull_request_can_only_ask_the_model_of_the_assistant" {
  command = apply

  assert {
    condition = toset([
      for condition in data.aws_iam_policy_document.evals_trust.statement[0].condition :
      "${condition.test} ${condition.variable} ${one(condition.values)}"
      ]) == toset([
      "StringEquals token.actions.githubusercontent.com:aud sts.amazonaws.com",
      "StringEquals token.actions.githubusercontent.com:sub repo:owner@7/evergreen@42:pull_request",
    ])
    error_message = "Only pull requests of this repository can ask the test questions."
  }

  assert {
    condition = {
      for statement in data.aws_iam_policy_document.evals.statement : one(statement.actions) => one(statement.resources)
      } == {
      "bedrock:InvokeModel" = "arn:aws:bedrock:us-east-1::foundation-model/openai.gpt-oss-120b-1:0"
    }
    error_message = "Another model could cost a lot more."
  }

  assert {
    condition = alltrue([
      for policy in data.aws_iam_policy_document.environment_boundary : flatten([
        for statement in policy.statement : tolist(statement.resources) if contains(statement.actions, "bedrock:InvokeModel")
      ]) == [local.assistant_model_arn]
    ])
    error_message = "No function can ask another model either."
  }
}

run "an_account_without_previews_has_no_role_for_pull_requests" {
  command   = apply
  state_key = "without_previews"

  variables {
    environments = ["production"]
  }

  assert {
    condition     = length(aws_iam_role.evals) == 0
    error_message = "Nothing in a pull request can reach the account of production."
  }
}

run "only_previews_can_delete_a_table_or_the_users" {
  command = apply

  assert {
    condition = {
      for action in ["dynamodb:DeleteTable", "cognito-idp:DeleteUserPool"] : action => [
        for environment, policy in data.aws_iam_policy_document.deploy : environment
        if anytrue([for statement in policy.statement : contains(statement.actions, action)])
      ]
      } == {
      "dynamodb:DeleteTable"       = ["preview"]
      "cognito-idp:DeleteUserPool" = ["preview"]
    }
    error_message = "The pipeline can't be allowed to delete the data of staging or production."
  }
}

run "the_pipeline_never_reads_a_secret" {
  command = apply

  assert {
    condition = !anytrue(flatten([
      for policy in concat(values(data.aws_iam_policy_document.deploy), [data.aws_iam_policy_document.drift]) : [
        for statement in policy.statement : [for action in statement.actions : startswith(action, "ssm:")]
      ]
    ]))
    error_message = "Only the functions can read the secrets."
  }
}

run "every_environment_starts_with_a_secret_that_nobody_knows" {
  command = apply

  assert {
    condition = {
      for environment, secret in aws_ssm_parameter.webhook_secret : environment => [secret.name, secret.type, secret.key_id]
      } == {
      preview    = ["/evergreen/preview/stripe/webhook-secret", "SecureString", "alias/evergreen-nonproduction"]
      staging    = ["/evergreen/staging/stripe/webhook-secret", "SecureString", "alias/evergreen-nonproduction"]
      production = ["/evergreen/production/stripe/webhook-secret", "SecureString", "alias/evergreen-production"]
    }
    error_message = "Every environment needs a secret that is encrypted with its own key."
  }

  assert {
    condition     = alltrue([for secret in aws_ssm_parameter.webhook_secret : secret.value_wo_version == 1])
    error_message = "The secret has to go through the write-only argument, which keeps it out of the state."
  }
}

run "every_environment_has_a_place_for_its_stripe_keys" {
  command = apply

  assert {
    condition = {
      for environment, key in aws_ssm_parameter.processor_key : environment => [key.name, key.type, key.key_id]
      } == {
      preview    = ["/evergreen/preview/stripe/processor-key", "SecureString", "alias/evergreen-nonproduction"]
      staging    = ["/evergreen/staging/stripe/processor-key", "SecureString", "alias/evergreen-nonproduction"]
      production = ["/evergreen/production/stripe/processor-key", "SecureString", "alias/evergreen-production"]
    }
    error_message = "Every environment needs a Stripe key that is encrypted with its own key."
  }

  assert {
    condition = {
      for environment, key in aws_ssm_parameter.api_key : environment => [key.name, key.type, key.key_id]
      } == {
      preview    = ["/evergreen/preview/stripe/api-key", "SecureString", "alias/evergreen-nonproduction"]
      staging    = ["/evergreen/staging/stripe/api-key", "SecureString", "alias/evergreen-nonproduction"]
      production = ["/evergreen/production/stripe/api-key", "SecureString", "alias/evergreen-production"]
    }
    error_message = "The API can change things at Stripe, so it can't share the key of the processor."
  }

  assert {
    condition = {
      for environment, key in aws_ssm_parameter.refunder_key : environment => [key.name, key.type, key.key_id]
      } == {
      preview    = ["/evergreen/preview/stripe/refunder-key", "SecureString", "alias/evergreen-nonproduction"]
      staging    = ["/evergreen/staging/stripe/refunder-key", "SecureString", "alias/evergreen-nonproduction"]
      production = ["/evergreen/production/stripe/refunder-key", "SecureString", "alias/evergreen-production"]
    }
    error_message = "Only one function can give money back, so its key can't be shared either."
  }

  assert {
    condition = alltrue([
      for key in concat(values(aws_ssm_parameter.processor_key), values(aws_ssm_parameter.api_key), values(aws_ssm_parameter.refunder_key)) :
      key.value_wo_version == 1
    ])
    error_message = "A new version would write over the key that the script saved."
  }
}

run "every_environment_hides_the_addresses_of_visitors_with_its_own_secret" {
  command = apply

  assert {
    condition = {
      for environment, secret in aws_ssm_parameter.visitor_secret : environment => [secret.name, secret.type, secret.key_id]
      } == {
      preview    = ["/evergreen/preview/visitor-secret", "SecureString", "alias/evergreen-nonproduction"]
      staging    = ["/evergreen/staging/visitor-secret", "SecureString", "alias/evergreen-nonproduction"]
      production = ["/evergreen/production/visitor-secret", "SecureString", "alias/evergreen-production"]
    }
    error_message = "Every environment needs a secret that is encrypted with its own key."
  }

  assert {
    condition     = alltrue([for secret in aws_ssm_parameter.visitor_secret : secret.value_wo_version == 1])
    error_message = "The secret has to go through the write-only argument, which keeps it out of the state."
  }
}

run "nobody_gets_alerts_without_an_address" {
  command = apply

  assert {
    condition     = length(aws_sns_topic_subscription.alerts) == 0
    error_message = "The address is optional."
  }
}

run "alerts_go_to_the_address" {
  command = apply

  variables {
    alert_email = "alerts@example.com"
  }

  assert {
    condition     = alltrue([for subscription in aws_sns_topic_subscription.alerts : subscription.protocol == "email"]) && length(aws_sns_topic_subscription.alerts) == 2
    error_message = "Both topics have to reach the address."
  }
}

run "an_alarm_can_only_send_alerts_of_its_own_environment" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy : environment => flatten([
        for statement in policy.statement : [for condition in statement.condition : tolist(condition.values)] if contains(statement.actions, "cloudwatch:PutMetricAlarm")
      ])
      } == {
      preview    = ["previews send no alerts"]
      staging    = ["arn:aws:sns:us-east-1:123456789012:evergreen-alerts-nonproduction"]
      production = ["arn:aws:sns:us-east-1:123456789012:evergreen-alerts-production"]
    }
    error_message = "An alarm can't start anything else, like stopping a server."
  }
}

run "a_preview_can_only_delete_preview_state" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy : environment => flatten([
        for statement in policy.statement : tolist(statement.resources) if statement.sid == "UnlockState"
      ])
      } == {
      preview    = ["arn:aws:s3:::evergreen-terraform-state-123456789012-us-east-1-an/preview/*"]
      staging    = ["arn:aws:s3:::evergreen-terraform-state-123456789012-us-east-1-an/staging/*.tflock"]
      production = ["arn:aws:s3:::evergreen-terraform-state-123456789012-us-east-1-an/production/*.tflock"]
    }
    error_message = "Staging and production state can't be deletable by the pipeline."
  }
}

run "roles_only_go_to_functions_schedules_workflows_and_rollouts" {
  command = apply

  assert {
    condition = distinct(flatten([
      for policy in data.aws_iam_policy_document.deploy : [
        for statement in policy.statement : [
          for condition in statement.condition : "${condition.test} ${condition.variable} ${join(" ", sort(condition.values))}"
        ] if contains(statement.actions, "iam:PassRole")
      ]
    ])) == tolist(["StringEquals iam:PassedToService codedeploy.amazonaws.com lambda.amazonaws.com scheduler.amazonaws.com states.amazonaws.com"])
    error_message = "A role can't be given to any other service."
  }
}

run "a_rule_can_only_reach_its_own_environment" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy_workflows : environment => flatten([
        for statement in policy.statement : [
          for condition in statement.condition : concat(["${condition.test} ${condition.variable}"], sort(condition.values))
        ] if contains(statement.actions, "events:PutTargets")
      ])
      } == {
      for environment, prefix in { preview = "evergreen-pr-*", staging = "evergreen-staging-*", production = "evergreen-production-*" } : environment => [
        "ForAllValues:ArnLike events:TargetArn",
        "arn:aws:lambda:us-east-1:123456789012:function:${prefix}",
        "arn:aws:sqs:us-east-1:123456789012:${prefix}",
      ]
    }
    error_message = "A rule can only send events to functions and queues of its own environment."
  }
}

run "only_previews_can_stop_workflows" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy_workflows : environment => flatten([
        for statement in policy.statement : sort(statement.resources) if contains(statement.actions, "states:StopExecution")
      ]) if anytrue([for statement in policy.statement : contains(statement.actions, "states:StopExecution")])
      } == {
      preview = [
        "arn:aws:states:us-east-1:123456789012:execution:evergreen-pr-*:*",
        "arn:aws:states:us-east-1:123456789012:stateMachine:evergreen-pr-*",
      ]
    }
    error_message = "The pipeline can't be allowed to stop the workflow of a real customer."
  }
}

run "a_preview_can_not_stop_the_release_of_staging" {
  command = apply

  assert {
    condition = toset([
      for environment, policy in data.aws_iam_policy_document.deploy_rollouts : environment
      if anytrue([for statement in policy.statement : contains(statement.actions, "codedeploy:StopDeployment")])
    ]) == toset(["production", "staging"])
    error_message = "Previews share an AWS account with staging, and AWS only lets a role stop all rollouts of an account or none."
  }
}

run "every_deploy_role_can_manage_its_workflows" {
  command = apply

  assert {
    condition = {
      for environment, attachment in aws_iam_role_policy_attachment.deploy_workflows : environment => attachment.role
      } == {
      preview    = "evergreen-deploy-preview"
      staging    = "evergreen-deploy-staging"
      production = "evergreen-deploy-production"
    }
    error_message = "Every deploy role needs the policy for the workflows."
  }
}

run "only_these_services_can_use_the_keys" {
  command = apply

  assert {
    condition = alltrue([
      for policy in data.aws_iam_policy_document.key : {
        for statement in policy.statement : one(one(statement.principals).identifiers) => sort(statement.actions) if one(statement.principals).type == "Service"
        } == {
        "cloudwatch.amazonaws.com"    = tolist(["kms:Decrypt", "kms:GenerateDataKey", "kms:GenerateDataKeyWithoutPlaintext"])
        "events.amazonaws.com"        = tolist(["kms:Decrypt", "kms:GenerateDataKey"])
        "delivery.logs.amazonaws.com" = tolist(["kms:Decrypt"])
      }
    ])
    error_message = "Alarms, event rules and the logs of a workflow need the key, and nothing else does."
  }
}

run "a_role_can_not_change_the_api_of_another_environment" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy : environment => flatten([
        for statement in policy.statement : [
          for condition in statement.condition :
          "${statement.effect} ${one(statement.actions)} ${condition.test} ${condition.variable} ${one(condition.values)}"
          if condition.test == "StringNotLike"
        ] if statement.sid == "LeaveOtherEnvironmentsAlone"
      ])
      } == {
      preview    = ["Deny apigateway:* StringNotLike aws:ResourceTag/Environment pr-*"]
      staging    = ["Deny apigateway:* StringNotLike aws:ResourceTag/Environment staging"]
      production = ["Deny apigateway:* StringNotLike aws:ResourceTag/Environment production"]
    }
    error_message = "Every deploy role has to be kept away from the APIs of other environments."
  }
}

run "policies_are_known_before_they_are_applied" {
  command = plan

  assert {
    condition = alltrue([
      for policy in concat(values(aws_iam_role_policy.deploy), values(aws_iam_policy.deploy_workflows), values(aws_iam_policy.environment_boundary), [aws_iam_role_policy.drift]) : policy.policy != ""
    ])
    error_message = "A plan has to show every policy in full, so their ARNs can't come from new resources."
  }
}

run "a_second_provider_is_not_created" {
  command = apply

  variables {
    create_github_provider = false
  }

  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 0
    error_message = "An account can only have one GitHub provider."
  }
}
