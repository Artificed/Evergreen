mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{}"
    }
  }

  mock_data "aws_kms_key" {
    defaults = {
      arn = "arn:aws:kms:us-east-1:123456789012:key/mock"
    }
  }

  mock_resource "aws_dynamodb_table" {
    defaults = {
      stream_arn = "arn:aws:dynamodb:us-east-1:123456789012:table/mock/stream/2026-12-22T00:00:00.000"
    }
  }

  mock_resource "aws_sqs_queue" {
    defaults = {
      arn = "arn:aws:sqs:us-east-1:123456789012:mock.fifo"
    }
  }

  mock_resource "aws_sfn_state_machine" {
    defaults = {
      arn = "arn:aws:states:us-east-1:123456789012:stateMachine:mock"
    }
  }

  mock_resource "aws_cloudwatch_event_rule" {
    defaults = {
      arn = "arn:aws:events:us-east-1:123456789012:rule/mock"
    }
  }

  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/mock"
    }
  }

  mock_resource "aws_lambda_layer_version" {
    defaults = {
      arn = "arn:aws:lambda:us-east-1:123456789012:layer:mock:1"
    }
  }

  mock_resource "aws_apigatewayv2_api" {
    defaults = {
      execution_arn = "arn:aws:execute-api:us-east-1:123456789012:mock"
    }
  }

  mock_resource "aws_cognito_user_pool" {
    defaults = {
      id       = "us-east-1_mock"
      endpoint = "cognito-idp.us-east-1.amazonaws.com/us-east-1_mock"
    }
  }

  mock_resource "aws_cognito_resource_server" {
    defaults = {
      scope_identifiers = ["evergreen/operate"]
    }
  }

  mock_resource "aws_s3_bucket" {
    defaults = {
      arn                         = "arn:aws:s3:::mock"
      bucket_regional_domain_name = "mock.s3.us-east-1.amazonaws.com"
    }
  }

  mock_resource "aws_cloudfront_function" {
    defaults = {
      arn = "arn:aws:cloudfront::123456789012:function/mock"
    }
  }

  mock_resource "aws_cloudfront_distribution" {
    defaults = {
      arn         = "arn:aws:cloudfront::123456789012:distribution/MOCK"
      domain_name = "mock.cloudfront.net"
    }
  }

  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:us-east-1:123456789012:log-group:mock"
    }
  }
}

mock_provider "aws" {
  alias = "untagged"
}

variables {
  account_id         = "123456789012"
  environment        = "pr-12"
  environment_type   = "preview"
  artifacts          = "./tests/fixtures"
  release            = "abc123"
  log_retention_days = 3
}

run "names_carry_the_environment" {
  command = apply

  assert {
    condition = alltrue([
      for name in [
        module.api.name,
        module.assistant.name,
        module.webhook.name,
        module.processor.name,
        module.publisher.name,
        module.canary.name,
        module.cleanup.name,
        module.cleanup_schedule.name,
        module.collector.name,
        module.notifier.name,
        module.reconciler.name,
        module.refunder.name,
        module.reminder.name,
        module.reporter.name,
        module.timer.name,
        module.watcher.name,
        module.table.name,
        module.answers.name,
        aws_cloudwatch_event_bus.billing.name,
        aws_cloudwatch_event_rule.failed_workflows.name,
        aws_iam_role.late_payments.name,
        aws_iam_role.wake_ups.name,
        aws_scheduler_schedule_group.wake_ups.name,
        aws_sfn_state_machine.late_payments.name,
        aws_sqs_queue.failures.name,
        aws_sqs_queue.unpublished.name,
        module.site.bucket,
      ] : startswith(name, "evergreen-pr-12-")
    ])
    error_message = "Every name has to match the pattern that the deploy role is allowed to manage."
  }
}

run "visitors_get_the_site_and_stripe_gets_the_api" {
  command = apply

  assert {
    condition     = output.url == "https://mock.cloudfront.net"
    error_message = "Visitors need the address of the site."
  }

  assert {
    condition     = output.api_url == module.http_api.url
    error_message = "Webhooks go straight to API Gateway."
  }
}

run "previews_have_no_firewall" {
  command = apply

  assert {
    condition     = length(module.firewall) == 0 && length(aws_pricingplanmanager_subscription.site) == 0
    error_message = "An account can only have three sites with a free plan."
  }
}

run "the_free_plan_pays_for_the_firewall" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition     = one(aws_pricingplanmanager_subscription.site[*].plan_tier) == "FREE"
    error_message = "Every other plan has a monthly price."
  }

  assert {
    condition     = one(aws_pricingplanmanager_subscription.site[*].resource_arns) == toset([module.site.arn, one(module.firewall[*].arn)])
    error_message = "A firewall outside of the plan has a monthly price."
  }
}

run "the_firewall_knows_every_address_that_works_without_a_login" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition     = local.logins == toset(["DELETE /v1/session/operator", "POST /v1/demo/session"])
    error_message = "The routes that everybody shares need a limit for each address too."
  }
}

run "previews_share_the_key_of_staging" {
  command = apply

  assert {
    condition     = data.aws_kms_key.data.key_id == "alias/evergreen-nonproduction"
    error_message = "A preview can't have a key of its own, because every key has a monthly price."
  }
}

run "production_has_its_own_key" {
  command = apply

  variables {
    environment      = "production"
    environment_type = "production"
  }

  assert {
    condition     = data.aws_kms_key.data.key_id == "alias/evergreen-production"
    error_message = "Production can't share its key with another environment."
  }
}

run "the_openapi_file_says_who_may_use_a_route" {
  command = apply

  assert {
    condition = { for route, settings in local.api_routes : route => join(" ", settings.roles) } == {
      "GET /v1/hello"               = ""
      "POST /v1/demo/session"       = ""
      "DELETE /v1/session/operator" = ""
      "GET /v1/invoices"            = "operator"
      "POST /v1/portal"             = "guest"
      "GET /v1/admin/customers"     = "guest operator"
    }
    error_message = "A route without a word about its security has to stay closed."
  }

  assert {
    condition = { for route, settings in local.api_routes : route => settings.burst } == {
      "GET /v1/hello"               = 40
      "POST /v1/demo/session"       = 10
      "DELETE /v1/session/operator" = 10
      "GET /v1/invoices"            = 40
      "POST /v1/portal"             = 40
      "GET /v1/admin/customers"     = 40
    }
    error_message = "What anybody can start needs a low limit."
  }
}

run "operators_come_back_to_their_page" {
  command = apply

  assert {
    condition     = local.operator_page == "https://mock.cloudfront.net/operator"
    error_message = "The login page only sends operators back to this address."
  }
}

run "the_api_only_gets_the_names_of_its_secrets" {
  command = apply

  assert {
    condition     = [local.api_key, local.visitor_secret] == ["/evergreen/preview/stripe/api-key", "/evergreen/preview/visitor-secret"]
    error_message = "All previews use the secrets of their type."
  }
}

run "the_api_can_only_use_exact_resources" {
  command = apply

  assert {
    condition = {
      for statement in data.aws_iam_policy_document.api.statement : statement.sid => sort(statement.resources)
      if !startswith(tolist(statement.actions)[0], "kms:")
      } == {
      ReadCustomers                               = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app"])
      FindCustomersByTheirStripeId                = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app"])
      CountDemoAccounts                           = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app"])
      SetMoneyAsideForAnswers                     = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app"])
      SeeTheHealthOfTheSite                       = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app"])
      KeepPlanChanges                             = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app"])
      SaveCustomersOnlyInOneTransaction           = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app"])
      ChangeQuestionsOnlyInOneTransaction         = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app"])
      SeeTheNextStepOfWorkflowsWithoutTheirTokens = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app"])
      ReadLists                                   = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app/index/lists"])
      KeepAnswers                                 = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-idempotency"])
      SeeWhetherWorkflowsAreRunning               = tolist(["arn:aws:states:us-east-1:123456789012:execution:evergreen-pr-12-late-payments:*"])
      SendEventsAgainAndQuestions = tolist([
        "arn:aws:sqs:us-east-1:123456789012:evergreen-pr-12-events.fifo",
        "arn:aws:sqs:us-east-1:123456789012:evergreen-pr-12-questions.fifo",
      ])
      SendFailedEventsBack                  = tolist(["arn:aws:sqs:us-east-1:123456789012:evergreen-pr-12-events-dead-letters.fifo"])
      UserPoolsHaveRandomIdsSoTheTagDecides = tolist(["arn:aws:cognito-idp:us-east-1:123456789012:userpool/*"])
      ReadTheStripeKeyAndTheVisitorSecret = tolist([
        "arn:aws:ssm:us-east-1:123456789012:parameter/evergreen/preview/stripe/api-key",
        "arn:aws:ssm:us-east-1:123456789012:parameter/evergreen/preview/visitor-secret",
      ])
    }
    error_message = "The API needs its two tables, the queues of events and questions and the one for failed events, its workflows, its user pool and its two secrets."
  }

  assert {
    condition = toset(flatten([
      for statement in data.aws_iam_policy_document.api.statement : tolist(statement.actions)
      ])) == toset([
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
    error_message = "The API makes guests, signs them in, reads and writes its rows, sends events and questions and looks at workflows."
  }

  assert {
    condition = alltrue([
      for statement in data.aws_iam_policy_document.api.statement :
      contains(statement.condition[*].variable, "kms:ViaService") if contains(statement.actions, "kms:Decrypt")
    ])
    error_message = "The API can only use the encryption key through the services that need it."
  }
}

run "the_api_only_reaches_the_rows_it_needs" {
  command = apply

  assert {
    condition = {
      for statement in data.aws_iam_policy_document.api.statement : statement.sid => sort(flatten([
        for condition in statement.condition : tolist(condition.values) if condition.test == "ForAllValues:StringLike"
      ])) if contains(statement.resources, module.table.arn)
      } == {
      ReadCustomers                               = tolist(["CUSTOMER#*"])
      FindCustomersByTheirStripeId                = tolist(["STRIPE#*"])
      CountDemoAccounts                           = tolist(["LIMIT#DEMO#*"])
      SetMoneyAsideForAnswers                     = tolist(["LIMIT#ASSISTANT#*"])
      SeeTheHealthOfTheSite                       = tolist(["HEALTH", "RECONCILIATION"])
      KeepPlanChanges                             = tolist(["CHANGE#*"])
      SaveCustomersOnlyInOneTransaction           = tolist(["CUSTOMER#*", "OUTBOX#*", "STRIPE#*"])
      ChangeQuestionsOnlyInOneTransaction         = tolist(["CUSTOMER#*"])
      SeeTheNextStepOfWorkflowsWithoutTheirTokens = tolist(["WAIT#*"])
    }
    error_message = "Every permission on the table has to name the rows it is for."
  }

  assert {
    condition = alltrue([
      for statement in data.aws_iam_policy_document.api.statement :
      contains([for condition in statement.condition : "${condition.test} ${condition.variable}"], "Null dynamodb:LeadingKeys")
      if contains(statement.resources, module.table.arn)
    ])
    error_message = "A request without a row would otherwise pass the check."
  }

  assert {
    condition = {
      for statement in data.aws_iam_policy_document.api.statement : statement.sid => one(flatten([
        for condition in statement.condition : tolist(condition.values) if condition.variable == "dynamodb:EnclosingOperation"
      ])) if endswith(statement.sid, "OnlyInOneTransaction")
      } == {
      SaveCustomersOnlyInOneTransaction   = "TransactWriteItems"
      ChangeQuestionsOnlyInOneTransaction = "TransactWriteItems"
    }
    error_message = "A customer can only be saved together with the way to find it, and a decision together with its message."
  }

  assert {
    condition = [
      for statement in data.aws_iam_policy_document.api.statement : {
        for condition in statement.condition : "${condition.test} ${condition.variable}" => sort(condition.values)
        if !strcontains(condition.variable, "LeadingKeys")
      } if statement.sid == "SeeTheNextStepOfWorkflowsWithoutTheirTokens"
      ] == [{
        "ForAllValues:StringEquals dynamodb:Attributes" = tolist(["pk", "sk", "step"])
        "StringEquals dynamodb:Select"                  = tolist(["SPECIFIC_ATTRIBUTES"])
    }]
    error_message = "Whoever has the token of a workflow can make it go on, so the API never gets to see one."
  }
}

run "users_of_other_environments_stay_out_of_reach" {
  command = apply

  assert {
    condition = [
      for statement in concat(data.aws_iam_policy_document.api.statement, data.aws_iam_policy_document.cleanup.statement) : [
        for condition in statement.condition : "${condition.test} ${condition.variable} ${one(condition.values)}"
      ] if anytrue([for action in statement.actions : startswith(action, "cognito-idp:")])
      ] == [
      ["StringEquals aws:ResourceTag/Environment pr-12"],
      ["StringEquals aws:ResourceTag/Environment pr-12"],
    ]
    error_message = "The ID of a user pool is random, so its tag has to say whose it is."
  }
}

run "the_cleanup_can_only_delete_users_and_read_one_key" {
  command = apply

  assert {
    condition = {
      for statement in data.aws_iam_policy_document.cleanup.statement : one(statement.resources) => sort(statement.actions)
      } == {
      "arn:aws:cognito-idp:us-east-1:123456789012:userpool/*"                         = tolist(["cognito-idp:AdminDeleteUser", "cognito-idp:ListUsers"])
      "arn:aws:ssm:us-east-1:123456789012:parameter/evergreen/preview/stripe/api-key" = tolist(["ssm:GetParameter"])
      "arn:aws:kms:us-east-1:123456789012:key/mock"                                   = tolist(["kms:Decrypt"])
    }
    error_message = "The rows of a demo account delete themselves, so the cleanup needs no table."
  }

  assert {
    condition = alltrue([
      for statement in data.aws_iam_policy_document.cleanup.statement :
      contains(statement.condition[*].variable, "kms:ViaService") if contains(statement.actions, "kms:Decrypt")
    ])
    error_message = "The cleanup can only use the encryption key through the service that needs it."
  }
}

run "the_webhook_only_gets_the_name_of_its_secret" {
  command = apply

  assert {
    condition     = local.webhook_secret == "/evergreen/preview/stripe/webhook-secret"
    error_message = "All previews use the signing secret of their type."
  }
}

run "the_webhook_can_only_use_exact_resources" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for statement in data.aws_iam_policy_document.webhook.statement : [
        for resource in statement.resources : !strcontains(resource, "*")
      ]
    ]))
    error_message = "The webhook needs the exact table, queue, secret and key."
  }

  assert {
    condition = toset(flatten([
      for statement in data.aws_iam_policy_document.webhook.statement : tolist(statement.actions)
    ])) == toset(["dynamodb:UpdateItem", "kms:Decrypt", "kms:GenerateDataKey", "sqs:SendMessage", "ssm:GetParameter"])
    error_message = "The webhook only stores events, queues them and reads one secret."
  }

  assert {
    condition = alltrue([
      for statement in data.aws_iam_policy_document.webhook.statement :
      contains(statement.condition[*].variable, "kms:ViaService") if contains(statement.actions, "kms:Decrypt")
    ])
    error_message = "The webhook can only use the key through the services that need it."
  }
}

run "the_processor_only_gets_the_name_of_its_key" {
  command = apply

  assert {
    condition     = local.processor_key == "/evergreen/preview/stripe/processor-key"
    error_message = "All previews use the Stripe key of their type."
  }
}

run "the_processor_can_only_use_exact_resources" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for statement in data.aws_iam_policy_document.processor.statement : [
        for resource in statement.resources : !strcontains(resource, "*")
      ]
    ]))
    error_message = "The processor needs the exact table, queue, Stripe key and encryption key."
  }

  assert {
    condition = toset(flatten([
      for statement in data.aws_iam_policy_document.processor.statement : tolist(statement.actions)
      ])) == toset([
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
    error_message = "The processor takes events from the queue, reads one key and saves changes."
  }

  assert {
    condition = toset(flatten([
      for statement in data.aws_iam_policy_document.processor.statement : tolist(statement.resources) if contains(statement.actions, "sqs:SendMessage")
    ])) == toset([module.events.dead_letters_arn])
    error_message = "The processor can put events aside, but it can't make new ones."
  }

  assert {
    condition = alltrue([
      for statement in data.aws_iam_policy_document.processor.statement :
      contains(statement.condition[*].variable, "kms:ViaService") if contains(statement.actions, "kms:Decrypt")
    ])
    error_message = "The processor can only use the encryption key through the services that need it."
  }
}

run "the_processor_only_reaches_the_rows_it_needs" {
  command = apply

  assert {
    condition = {
      for statement in data.aws_iam_policy_document.processor.statement : "${statement.sid} ${one(statement.actions)}" => sort(flatten([
        for condition in statement.condition : tolist(condition.values) if condition.test == "ForAllValues:StringLike"
      ])) if startswith(tolist(statement.actions)[0], "dynamodb:")
      } == {
      "ReadEventsAndLookups dynamodb:GetItem"                    = tolist(["EVENT#*", "STRIPE#*"])
      "ReadCustomers dynamodb:Query"                             = tolist(["CUSTOMER#*"])
      "MarkEvents dynamodb:UpdateItem"                           = tolist(["EVENT#*"])
      "SaveChangesOnlyInOneTransaction dynamodb:PutItem"         = tolist(["CUSTOMER#*", "OUTBOX#*"])
      "CountExperimentsOnlyInOneTransaction dynamodb:UpdateItem" = tolist(["CUSTOMER#*"])
    }
    error_message = "Every permission on the table has to name the rows it is for."
  }

  assert {
    condition = alltrue([
      for statement in data.aws_iam_policy_document.processor.statement :
      contains([for condition in statement.condition : "${condition.test} ${condition.variable}"], "Null dynamodb:LeadingKeys")
      if startswith(tolist(statement.actions)[0], "dynamodb:")
    ])
    error_message = "A request without a row would otherwise pass the check."
  }

  assert {
    condition = {
      for statement in data.aws_iam_policy_document.processor.statement : statement.sid => one(flatten([
        for condition in statement.condition : tolist(condition.values) if condition.variable == "dynamodb:EnclosingOperation"
      ])) if endswith(statement.sid, "OnlyInOneTransaction")
      } == {
      SaveChangesOnlyInOneTransaction      = "TransactWriteItems"
      CountExperimentsOnlyInOneTransaction = "TransactWriteItems"
    }
    error_message = "A change can only be saved together with its message."
  }
}

run "the_processor_gets_only_what_failed_back" {
  command = apply

  assert {
    condition     = aws_lambda_event_source_mapping.events.function_response_types == toset(["ReportBatchItemFailures"])
    error_message = "One failed event can't bring the whole batch back."
  }

  assert {
    condition     = one(aws_lambda_event_source_mapping.events.scaling_config).maximum_concurrency == 2
    error_message = "The queue has to leave room for the API."
  }
}

run "events_wait_much_longer_than_questions" {
  command = apply

  assert {
    condition     = module.events.most_tries == 100 && module.questions.most_tries == 3
    error_message = "An event has to get through an outage at Stripe, and nobody waits hours for an answer."
  }
}

run "the_assistant_can_only_ask_one_model" {
  command = apply

  assert {
    condition = {
      for statement in data.aws_iam_policy_document.assistant.statement : statement.sid => one(statement.resources)
      if anytrue([for action in statement.actions : startswith(action, "bedrock:")])
      } == {
      AskOneModel                           = "arn:aws:bedrock:us-east-1::foundation-model/openai.gpt-oss-120b-1:0"
      TheAttackCheckOnlyAcceptsAllResources = "*"
    }
    error_message = "Another model could cost a lot more."
  }

  assert {
    condition     = one(aws_lambda_event_source_mapping.questions.scaling_config).maximum_concurrency == 2
    error_message = "The queue has to leave room for the API."
  }
}

run "refunds_have_a_key_of_their_own" {
  command = apply

  assert {
    condition     = local.refunder_key == "/evergreen/preview/stripe/refunder-key"
    error_message = "No other function can use the key that gives money back."
  }
}

run "the_publisher_can_only_use_its_own_stream_bus_and_queue" {
  command = apply

  assert {
    condition = {
      for statement in data.aws_iam_policy_document.publisher.statement : statement.sid => one(statement.resources)
      if !startswith(tolist(statement.actions)[0], "kms:")
      } == {
      ReadTheStream                         = "arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-12-app/stream/*"
      ListingStreamsOnlyAcceptsAllResources = "*"
      PublishOnlyBillingEvents              = "arn:aws:events:us-east-1:123456789012:event-bus/evergreen-pr-12-billing"
      KeepWhatCouldNotBePublished           = "arn:aws:sqs:us-east-1:123456789012:evergreen-pr-12-unpublished"
    }
    error_message = "The publisher only moves messages from one stream to one bus."
  }

  assert {
    condition = toset(flatten([
      for statement in data.aws_iam_policy_document.publisher.statement : tolist(statement.actions)
      ])) == toset([
      "dynamodb:DescribeStream",
      "dynamodb:GetRecords",
      "dynamodb:GetShardIterator",
      "dynamodb:ListStreams",
      "events:PutEvents",
      "kms:Decrypt",
      "kms:GenerateDataKey",
      "sqs:SendMessage",
    ])
    error_message = "The publisher never reads or writes the table itself."
  }

  assert {
    condition = alltrue([
      for statement in data.aws_iam_policy_document.publisher.statement :
      contains(statement.condition[*].variable, "kms:ViaService") if contains(statement.actions, "kms:Decrypt")
    ])
    error_message = "The publisher can only use the encryption key through the services that need it."
  }

  assert {
    condition = flatten([
      for statement in data.aws_iam_policy_document.publisher.statement : [
        for condition in statement.condition : "${condition.test} ${condition.variable} ${one(condition.values)}"
      ] if contains(statement.actions, "events:PutEvents")
      ]) == [
      "ForAllValues:StringEquals events:detail-type Billing event applied",
      "ForAllValues:StringEquals events:source evergreen.billing",
      "Null events:detail-type false",
      "Null events:source false",
    ]
    error_message = "The publisher can't send events in the name of something else."
  }
}

run "the_publisher_only_wakes_up_for_messages" {
  command = apply

  assert {
    condition = jsondecode(one(one(aws_lambda_event_source_mapping.messages.filter_criteria).filter).pattern) == {
      dynamodb = { NewImage = { pk = { S = [{ prefix = "OUTBOX#" }] } } }
    }
    error_message = "Other rows and deleted rows can't start the publisher."
  }
}

run "a_message_that_can_not_be_published_does_not_block_the_rest" {
  command = apply

  assert {
    condition = (
      aws_lambda_event_source_mapping.messages.bisect_batch_on_function_error &&
      aws_lambda_event_source_mapping.messages.maximum_record_age_in_seconds == 3600 &&
      aws_lambda_event_source_mapping.messages.function_response_types == toset(["ReportBatchItemFailures"])
    )
    error_message = "A message is tried for an hour, and the ones after it can't wait for longer."
  }

  assert {
    condition     = one(one(aws_lambda_event_source_mapping.messages.destination_config).on_failure).destination_arn == aws_sqs_queue.unpublished.arn
    error_message = "What could not be published has to be kept."
  }
}

run "a_preview_has_no_alarms" {
  command = apply

  assert {
    condition     = length(local.alarms) == 0
    error_message = "Every alarm after the tenth has a price, and nobody gets the alerts of a preview."
  }

  assert {
    condition     = length(local.alarm_topic_arns) == 0
    error_message = "The queue for events makes no alarm when there's nobody to tell."
  }
}

run "staging_sends_alerts" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition = alltrue([
      for alarm in concat(
        aws_cloudwatch_metric_alarm.assistant_budget,
        aws_cloudwatch_metric_alarm.assistant_failures,
        aws_cloudwatch_metric_alarm.canary,
        aws_cloudwatch_metric_alarm.cleanup,
        aws_cloudwatch_metric_alarm.crashes,
        aws_cloudwatch_metric_alarm.failures,
        aws_cloudwatch_metric_alarm.flood,
        aws_cloudwatch_metric_alarm.reconciler,
        aws_cloudwatch_metric_alarm.unpublished,
      ) :
      alarm.alarm_actions == toset(["arn:aws:sns:us-east-1:123456789012:evergreen-alerts-nonproduction"])
    ])
    error_message = "Every alarm has to send an alert."
  }

  assert {
    condition = {
      for alarm in concat(aws_cloudwatch_metric_alarm.failures, aws_cloudwatch_metric_alarm.unpublished) : alarm.dimensions.QueueName => alarm.threshold
      } == {
      (aws_sqs_queue.failures.name)    = 0
      (aws_sqs_queue.unpublished.name) = 0
    }
    error_message = "One message is enough."
  }

  assert {
    condition     = one(aws_cloudwatch_metric_alarm.cleanup[*].threshold) == 3 && one(aws_cloudwatch_metric_alarm.cleanup[*].dimensions).FunctionName == module.cleanup.name
    error_message = "Lambda tries a failed run two more times, so the third failure is the last one."
  }

  assert {
    condition     = one(aws_cloudwatch_metric_alarm.crashes[*].dimensions).FunctionName == module.processor.name
    error_message = "An event that stops the processor every time would only reach the dead-letter queue after hours."
  }

  assert {
    condition = local.alarms == tolist([
      "evergreen-staging-assistant-budget",
      "evergreen-staging-assistant-failures",
      "evergreen-staging-canary",
      "evergreen-staging-cleanup",
      "evergreen-staging-crashes",
      "evergreen-staging-events-dead-letters",
      "evergreen-staging-failures",
      "evergreen-staging-flood",
      "evergreen-staging-questions-dead-letters",
      "evergreen-staging-reconciler",
      "evergreen-staging-rollout",
      "evergreen-staging-unpublished",
    ])
    error_message = "The dashboard shows the alarms of this list, so none can be missing."
  }
}

run "a_flood_costs_money_even_when_every_request_is_refused" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition = (
      one(aws_cloudwatch_metric_alarm.flood[*].metric_name) == "Count" &&
      one(aws_cloudwatch_metric_alarm.flood[*].dimensions) == tomap({ ApiId = module.http_api.id }) &&
      one(aws_cloudwatch_metric_alarm.flood[*].threshold) == 2500
    )
    error_message = "The alarm has to count every request to the API, also the ones that don't come through the site."
  }
}

run "a_preview_only_has_a_canary_for_the_pipeline" {
  command = apply

  assert {
    condition     = length(module.canary_schedule) == 0
    error_message = "Nobody watches a preview, so its canary only runs when the pipeline starts it."
  }
}

run "the_canary_of_staging_runs_by_itself" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition     = one(module.canary_schedule[*].name) == "evergreen-staging-canary"
    error_message = "The schedule belongs to the canary."
  }

  assert {
    condition     = one(aws_cloudwatch_metric_alarm.canary[*].dimensions) == tomap({ FunctionName = "evergreen-staging-canary", Resource = "evergreen-staging-canary:live" })
    error_message = "The runs that the pipeline starts to try a new release don't count."
  }

  assert {
    condition     = one(aws_cloudwatch_metric_alarm.canary[*].insufficient_data_actions) == toset(["arn:aws:sns:us-east-1:123456789012:evergreen-alerts-nonproduction"])
    error_message = "A canary that doesn't run is a problem too."
  }
}

run "a_preview_has_no_health_to_report" {
  command = apply

  assert {
    condition     = length(module.reporter_schedule) == 0
    error_message = "A preview has neither objectives nor alarms."
  }
}

run "staging_reports_its_health_by_itself" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition     = one(module.reporter_schedule[*].name) == "evergreen-staging-reporter"
    error_message = "The schedule belongs to the reporter."
  }
}

run "nobody_compares_a_preview_with_stripe" {
  command = apply

  assert {
    condition     = length(module.reconciler_schedule) == 0 && length(aws_cloudwatch_log_metric_filter.differences) == 0
    error_message = "Stripe's events don't reach a preview, so every account in it would be different."
  }
}

run "staging_is_compared_with_stripe_every_night" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition     = one(module.reconciler_schedule[*].name) == "evergreen-staging-reconciler"
    error_message = "The schedule belongs to the comparison."
  }

  assert {
    condition = {
      for filter in aws_cloudwatch_log_metric_filter.differences :
      "${filter.log_group_name} ${filter.pattern}" => "${one(filter.metric_transformation).namespace} ${one(filter.metric_transformation).name} ${one(filter.metric_transformation).value}"
      } == {
      "/aws/lambda/evergreen-staging-reconciler { $.message = \"Corrected a customer\" }" = "Evergreen/staging Differences 1"
      "/aws/lambda/evergreen-staging-reconciler { $.message = \"Compared with Stripe\" }" = "Evergreen/staging Differences $.failed"
    }
    error_message = "A correction counts at once, even when the comparison breaks after it."
  }

  assert {
    condition = (
      one(aws_cloudwatch_metric_alarm.reconciler[*].threshold) == 0 &&
      one(aws_cloudwatch_metric_alarm.reconciler[*].metric_name) == "Differences" &&
      one(aws_cloudwatch_metric_alarm.reconciler[*].namespace) == "Evergreen/staging"
    )
    error_message = "One difference is enough, because it means that an event was missed or handled wrongly."
  }

  assert {
    condition     = one(aws_cloudwatch_metric_alarm.reconciler[*].insufficient_data_actions) == toset(["arn:aws:sns:us-east-1:123456789012:evergreen-alerts-nonproduction"])
    error_message = "A night without a comparison is a problem too."
  }
}

run "a_preview_is_not_measured" {
  command = apply

  assert {
    condition     = length(module.objective) == 0 && length(aws_cloudwatch_log_metric_filter.assistant) == 0 && length(aws_cloudwatch_dashboard.overview) == 0 && length(aws_cloudwatch_query_definition.search) == 0
    error_message = "Every metric has a price, and nobody promises anything about a preview."
  }
}

run "staging_is_measured_without_alerts" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition     = { for name, objective in module.objective : name => objective.goal } == { access = 0.99, changes = 0.995, webhooks = 0.999 }
    error_message = "Every objective has to be measured."
  }

  assert {
    condition     = alltrue([for objective in module.objective : objective.namespace == "Evergreen/staging" && length(objective.alarms) == 0])
    error_message = "Only the customers of the live site were promised something."
  }

  assert {
    condition     = alltrue([for objective in local.objectives : startswith(objective.promise, "${objective.goal * 100}% of the ")])
    error_message = "An alert can't promise something else than what is measured."
  }

  assert {
    condition = { for name, objective in local.objectives : name => objective.log } == {
      access   = "/aws/vendedlogs/apigateway/evergreen-staging-http"
      changes  = "/aws/lambda/evergreen-staging-processor"
      webhooks = "/aws/vendedlogs/apigateway/evergreen-staging-http"
    }
    error_message = "API Gateway sees what the callers see, and only the processor knows when an event was applied."
  }
}

run "the_assistant_warns_before_its_money_is_gone" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition = {
      for name, filter in aws_cloudwatch_log_metric_filter.assistant : name => [filter.log_group_name, one(filter.metric_transformation).name, one(filter.metric_transformation).value]
      } == {
      AssistantBudgetUsed = ["/aws/lambda/evergreen-staging-assistant", "AssistantBudgetUsed", "$.budget_used"]
      AssistantFailures   = ["/aws/lambda/evergreen-staging-assistant", "AssistantFailures", "1"]
    }
    error_message = "Both numbers come from the log of the assistant."
  }

  assert {
    condition = (
      one(aws_cloudwatch_metric_alarm.assistant_budget[*].metric_name) == "AssistantBudgetUsed" &&
      one(aws_cloudwatch_metric_alarm.assistant_budget[*].threshold) == 0.8
    )
    error_message = "A warning after all the money is gone comes too late."
  }

  assert {
    condition = (
      one(aws_cloudwatch_metric_alarm.assistant_failures[*].metric_name) == "AssistantFailures" &&
      one(aws_cloudwatch_metric_alarm.assistant_failures[*].threshold) == 3
    )
    error_message = "One wrong answer isn't an outage."
  }
}

run "one_dashboard_shows_everything" {
  command = apply

  variables {
    environment      = "production"
    environment_type = "production"
  }

  assert {
    condition     = one(aws_cloudwatch_dashboard.overview[*].dashboard_name) == "evergreen-production-overview"
    error_message = "The pipeline can only change dashboards of its own environment."
  }

  assert {
    condition     = length(flatten([for graph in local.graphs : [for metric in graph.metrics : metric[0] if can(tostring(metric[0]))]])) <= 50
    error_message = "A dashboard is only free with up to 50 metrics."
  }

  assert {
    condition = [
      for widget in jsondecode(one(aws_cloudwatch_dashboard.overview[*].dashboard_body)).widgets : widget.properties.alarms if widget.type == "alarm"
    ] == [[for alarm in local.alarms : "arn:aws:cloudwatch:us-east-1:123456789012:alarm:${alarm}"]]
    error_message = "Every alarm has to be on the dashboard."
  }

  assert {
    condition = alltrue([
      for name in ["access", "changes", "webhooks"] :
      strcontains(one(aws_cloudwatch_dashboard.overview[*].dashboard_body), "IF((total_${name} - good_${name})")
    ])
    error_message = "The graph has to use the same calculation as the alarms."
  }
}

run "one_search_finds_the_story_of_a_webhook" {
  command = apply

  variables {
    environment      = "production"
    environment_type = "production"
  }

  assert {
    condition     = sort([for search in aws_cloudwatch_query_definition.search : search.name]) == tolist(["evergreen-production/Errors", "evergreen-production/One account", "evergreen-production/One webhook"])
    error_message = "Staging's searches are in the same AWS account as others, so each name says where it looks."
  }

  assert {
    condition = alltrue([
      for search in aws_cloudwatch_query_definition.search :
      toset(search.log_group_names) == toset([for function in local.functions : "/aws/lambda/${function.name}"])
    ])
    error_message = "The part of a story that happened in another function would be missing."
  }
}

run "the_live_site_watches_its_error_budgets" {
  command = apply

  variables {
    environment      = "production"
    environment_type = "production"
  }

  assert {
    condition     = { for name, objective in module.objective : name => length(objective.alarms) } == { access = 2, changes = 2, webhooks = 2 }
    error_message = "Every objective needs a fast and a slow alarm."
  }
}

run "the_workflow_starts_the_real_functions" {
  command = apply

  assert {
    condition = {
      for name, state in jsondecode(aws_sfn_state_machine.late_payments.definition).States : name => state.Arguments.FunctionName if state.Type == "Task"
      } == {
      "First email"    = "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-12-reminder:live"
      "Wait for day 3" = "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-12-timer:live"
      "Reminder"       = "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-12-reminder:live"
      "Wait for day 7" = "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-12-timer:live"
      "Last email"     = "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-12-reminder:live"
    }
    error_message = "Every step has to start the function of this environment."
  }

  assert {
    condition     = local.watcher_arn == "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-12-watcher:live" && local.watcher_arn == module.watcher.arn
    error_message = "A schedule has to wake up the watcher of this environment."
  }
}

run "everything_starts_the_version_with_the_traffic" {
  command = apply

  assert {
    condition = [
      for trigger in [aws_lambda_event_source_mapping.events, aws_lambda_event_source_mapping.messages, aws_lambda_event_source_mapping.questions] : trigger.function_name
    ] == [module.processor.arn, module.publisher.arn, module.assistant.arn]
    error_message = "A queue that skips the alias would start a release that nobody has tried yet."
  }

  assert {
    condition     = alltrue([for function in values(local.functions) : endswith(function.arn, ":live")])
    error_message = "The ARN that everything uses has to have the alias."
  }
}

run "what_started_without_the_alias_can_still_finish" {
  command = apply

  assert {
    condition = {
      for statement in concat(data.aws_iam_policy_document.late_payments.statement, data.aws_iam_policy_document.wake_ups.statement) : one(statement.sid[*]) => sort(statement.resources)
      if contains(statement.actions, "lambda:InvokeFunction") && statement.sid != "FinishWhatStartedWithoutTheAlias"
      } == {
      StartTheSteps   = tolist(["arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-12-reminder:live", "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-12-timer:live"])
      StartTheWatcher = tolist(["arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-12-watcher:live"])
    }
    error_message = "New workflows and schedules only use the alias."
  }

  assert {
    condition = sort(flatten([
      for statement in concat(data.aws_iam_policy_document.late_payments.statement, data.aws_iam_policy_document.wake_ups.statement) :
      tolist(statement.resources) if statement.sid == "FinishWhatStartedWithoutTheAlias"
      ])) == tolist([
      "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-12-reminder",
      "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-12-timer",
      "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-12-watcher",
    ])
    error_message = "A workflow that is still running keeps the ARNs that it started with."
  }
}

run "every_function_takes_part_in_a_rollout" {
  command = apply

  assert {
    condition = {
      for group, function in output.rollout.functions : group => function.name
      } == {
      for group in [
        "api", "assistant", "canary", "cleanup", "collector", "notifier", "processor",
        "publisher", "reconciler", "refunder", "reminder", "reporter", "timer", "watcher", "webhook",
      ] : group => "evergreen-pr-12-${group}"
    }
    error_message = "A function that is left out would keep its first version forever."
  }

  assert {
    condition     = output.rollout.application == "evergreen-pr-12-rollout" && output.rollout.release == "abc123" && output.rollout.alarm == null
    error_message = "A preview gets a new release at once, without an alarm."
  }
}

run "staging_shifts_its_traffic_step_by_step" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition     = output.rollout.alarm == "evergreen-staging-rollout"
    error_message = "Staging has to try the way that production gets its releases."
  }
}

run "the_workflow_keeps_its_tokens_to_itself" {
  command = apply

  assert {
    condition = (
      one(aws_sfn_state_machine.late_payments.logging_configuration).level == "ALL" &&
      one(aws_sfn_state_machine.late_payments.logging_configuration).include_execution_data == false
    )
    error_message = "The logs show every step, but the data has the tokens that continue them."
  }

  assert {
    condition = (
      one(aws_sfn_state_machine.late_payments.encryption_configuration).type == "CUSTOMER_MANAGED_KMS_KEY" &&
      one(aws_sfn_state_machine.late_payments.encryption_configuration).kms_key_id == data.aws_kms_key.data.arn
    )
    error_message = "The data of a run has to be encrypted with our own key."
  }
}

run "a_workflow_that_fails_is_kept" {
  command = apply

  assert {
    condition = jsondecode(aws_cloudwatch_event_rule.failed_workflows.event_pattern) == {
      source        = ["aws.states"]
      "detail-type" = ["Step Functions Execution Status Change"]
      detail = {
        stateMachineArn = ["arn:aws:states:us-east-1:123456789012:stateMachine:evergreen-pr-12-late-payments"]
        status          = ["ABORTED", "FAILED", "TIMED_OUT"]
      }
    }
    error_message = "Only the workflows of this environment that didn't reach their end belong in the queue."
  }

  assert {
    condition     = aws_cloudwatch_event_target.failed_workflows.arn == aws_sqs_queue.failures.arn
    error_message = "A failed workflow has to end up in the queue with the alarm."
  }
}

run "no_listener_hears_what_evergreen_did_itself" {
  command = apply

  assert {
    condition = alltrue([
      for listener in ["notifier", "watcher"] :
      local.patterns[listener].detail.event.source == ["stripe", "reconciliation"]
    ])
    error_message = "A step of the workflow would start the function that made it again."
  }

  assert {
    condition     = local.patterns.collector.detail.event.new_card == [true]
    error_message = "Only a new card is a reason to try a payment again."
  }

  assert {
    condition     = local.patterns.refunder.detail.event == { source = ["evergreen"], type = ["refund.approved"] }
    error_message = "Only the approval of a person sends money back."
  }

  assert {
    condition     = keys(local.patterns) == keys(local.listeners)
    error_message = "Every pattern needs its function."
  }
}

run "a_preview_works_with_the_real_stripe" {
  command = apply

  assert {
    condition     = length(module.stripe_stand_in) + length(local.stripe_stand_in) + length(local.faults_settings) + length(local.faults_layer) == 0
    error_message = "Only a drill can have a stand-in for Stripe."
  }

  assert {
    condition     = one(aws_lambda_event_source_mapping.events.scaling_config).maximum_concurrency == 2
    error_message = "Stripe's test system only answers 25 requests a second."
  }
}

run "a_drill_never_reaches_the_real_stripe" {
  command   = apply
  state_key = "drill"

  variables {
    environment = "pr-0"
    drill       = { webhooks_per_second = 200, processors = 60, faults = true }
  }

  assert {
    condition     = keys(local.stripe_stand_in) == tolist(["STRIPE_STAND_IN_URL"])
    error_message = "The processor has to ask the stand-in."
  }

  assert {
    condition     = one(aws_lambda_event_source_mapping.events.scaling_config).maximum_concurrency == 60
    error_message = "The stand-in has no limit, so the drill decides how many processors run."
  }

  assert {
    condition     = toset(keys(aws_iam_role_policy.faults)) == toset(["processor", "stripe", "webhook"])
    error_message = "Only these functions take part in a drill."
  }

  assert {
    condition = toset(flatten([
      for statement in data.aws_iam_policy_document.faults.statement : [
        for action in statement.actions : "${action} ${one(statement.resources)}"
      ]
      ])) == toset([
      "s3:GetObject arn:aws:s3:::evergreen-faults-123456789012-us-east-1-an/evergreen-pr-0/*",
      "s3:ListBucket arn:aws:s3:::evergreen-faults-123456789012-us-east-1-an",
    ])
    error_message = "A function can only read the faults of its own drill."
  }
}

run "staging_and_production_can_not_be_used_for_a_drill" {
  command = plan

  variables {
    environment      = "staging"
    environment_type = "staging"
    drill            = { webhooks_per_second = 200, processors = 60, faults = false }
  }

  expect_failures = [var.drill]
}
