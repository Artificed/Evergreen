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
        module.webhook.name,
        module.processor.name,
        module.table.name,
      ] : startswith(name, "evergreen-pr-12-")
    ])
    error_message = "Every name has to match the pattern that the deploy role is allowed to manage."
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
      "sqs:DeleteMessage",
      "sqs:GetQueueAttributes",
      "sqs:ReceiveMessage",
      "ssm:GetParameter",
    ])
    error_message = "The processor takes events from the queue, reads one key and saves changes."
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
      for statement in data.aws_iam_policy_document.processor.statement : one(statement.actions) => sort(flatten([
        for condition in statement.condition : tolist(condition.values) if condition.test == "ForAllValues:StringLike"
      ])) if startswith(tolist(statement.actions)[0], "dynamodb:")
      } == {
      "dynamodb:GetItem"    = tolist(["EVENT#*", "STRIPE#*"])
      "dynamodb:PutItem"    = tolist(["CUSTOMER#*", "OUTBOX#*"])
      "dynamodb:Query"      = tolist(["CUSTOMER#*"])
      "dynamodb:UpdateItem" = tolist(["EVENT#*"])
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
    condition = [
      for statement in data.aws_iam_policy_document.processor.statement : one(flatten([
        for condition in statement.condition : tolist(condition.values) if condition.variable == "dynamodb:EnclosingOperation"
      ])) if contains(statement.actions, "dynamodb:PutItem")
    ] == ["TransactWriteItems"]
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
    error_message = "The queue has to leave room for the API, because the account only runs 10 functions at once."
  }
}
