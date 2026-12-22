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
      for name in [module.api.name, module.webhook.name, module.table.name] : startswith(name, "evergreen-pr-12-")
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
