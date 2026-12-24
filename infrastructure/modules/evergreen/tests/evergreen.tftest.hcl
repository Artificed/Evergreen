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

run "names_match_the_deploy_role" {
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
        module.idempotency.name,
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
    error_message = "Every name has to start with evergreen-pr-12-, otherwise the deploy role can't manage it."
  }
}

run "previews_have_no_firewall" {
  command = apply

  assert {
    condition     = length(module.firewall) == 0 && length(aws_pricingplanmanager_subscription.site) == 0
    error_message = "A preview can't have a firewall, because an account can only have three free plans."
  }
}

run "the_free_plan_includes_the_firewall" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition     = one(aws_pricingplanmanager_subscription.site[*].resource_arns) == toset([module.site.arn, one(module.firewall[*].arn)])
    error_message = "The firewall has to be in the free plan of the site, otherwise it has a monthly price."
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

run "roles_and_limits_come_from_the_openapi_file" {
  command = apply

  assert {
    condition = { for route, settings in local.api_routes : route => join(" ", settings.roles) } == {
      "GET /v1/version"             = ""
      "POST /v1/demo/session"       = ""
      "DELETE /v1/session/operator" = ""
      "GET /v1/invoices"            = "operator"
      "POST /v1/portal"             = "guest"
      "GET /v1/admin/customers"     = "guest operator"
    }
    error_message = "A route without security in the file can only be for operators."
  }

  assert {
    condition = { for route, settings in local.api_routes : route => settings.burst } == {
      "GET /v1/version"             = 40
      "POST /v1/demo/session"       = 10
      "DELETE /v1/session/operator" = 10
      "GET /v1/invoices"            = 40
      "POST /v1/portal"             = 40
      "GET /v1/admin/customers"     = 40
    }
    error_message = "Every route without a login needs the strict limit, apart from GET."
  }
}

run "previews_have_no_monitoring" {
  command = apply

  assert {
    condition     = length(local.alarms) + length(local.alarm_topic_arns) == 0
    error_message = "A preview can't have alarms."
  }

  assert {
    condition     = length(module.objective) + length(aws_cloudwatch_log_metric_filter.assistant) + length(aws_cloudwatch_dashboard.overview) + length(aws_cloudwatch_query_definition.search) == 0
    error_message = "A preview can't have objectives, metrics, a dashboard or saved queries."
  }
}

run "every_alarm_sends_alerts" {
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
        aws_cloudwatch_metric_alarm.notifier,
        aws_cloudwatch_metric_alarm.reconciler,
        aws_cloudwatch_metric_alarm.server_errors,
        aws_cloudwatch_metric_alarm.unpublished,
      ) :
      alarm.alarm_actions == toset(["arn:aws:sns:us-east-1:123456789012:evergreen-alerts-nonproduction"]) &&
      strcontains(alarm.alarm_description, "${local.runbook}#")
    ])
    error_message = "Every alarm has to send an alert with a link to its runbook."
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
      "evergreen-staging-notifier",
      "evergreen-staging-questions-dead-letters",
      "evergreen-staging-reconciler",
      "evergreen-staging-rollout",
      "evergreen-staging-server-errors",
      "evergreen-staging-unpublished",
    ])
    error_message = "The list has to have every alarm, because the dashboard and the reporter use it."
  }
}

run "api_alarms_count_every_request" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition = {
      for alarm in concat(aws_cloudwatch_metric_alarm.flood, aws_cloudwatch_metric_alarm.server_errors) : alarm.metric_name => alarm.dimensions
      } == {
      "5xx" = tomap({ ApiId = module.http_api.id })
      Count = tomap({ ApiId = module.http_api.id })
    }
    error_message = "The alarms have to count every request to the API, also the ones that never reach a function."
  }

  assert {
    condition = (
      one(aws_cloudwatch_metric_alarm.flood[*].threshold) <=
      one(aws_cloudwatch_metric_alarm.flood[*].period) * local.api_routes["POST /v1/demo/session"].requests_per_second
    )
    error_message = "A flood that keeps visitors from starting a demo has to set off the alarm."
  }
}

run "a_silent_notifier_sets_off_an_alarm" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition = (
      one(aws_cloudwatch_metric_alarm.notifier[*].dimensions) == tomap({ FunctionName = module.notifier.name }) &&
      one(aws_cloudwatch_metric_alarm.notifier[*].treat_missing_data) == "breaching"
    )
    error_message = "A function that doesn't run sends no metrics, so missing data has to set off the alarm."
  }
}

run "every_promise_starts_with_its_goal" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition     = alltrue([for objective in local.objectives : startswith(objective.promise, "${objective.goal * 100}% of the ")])
    error_message = "Every promise has to start with the goal that is measured."
  }
}

run "the_dashboard_is_free_and_shows_every_alarm" {
  command = apply

  variables {
    environment      = "production"
    environment_type = "production"
  }

  assert {
    condition     = length(flatten([for graph in local.graphs : [for metric in graph.metrics : metric[0] if can(tostring(metric[0]))]])) <= 50
    error_message = "A dashboard with more than 50 metrics has a price."
  }

  assert {
    condition = [
      for widget in jsondecode(one(aws_cloudwatch_dashboard.overview[*].dashboard_body)).widgets : widget.properties.alarms if widget.type == "alarm"
    ] == [[for alarm in local.alarms : "arn:aws:cloudwatch:us-east-1:123456789012:alarm:${alarm}"]]
    error_message = "Every alarm has to be on the dashboard."
  }
}

run "production_says_when_the_demo_is_closed" {
  command = apply

  variables {
    environment      = "production"
    environment_type = "production"
  }

  assert {
    condition = (
      one(aws_cloudwatch_log_metric_filter.demo_accounts[*].metric_transformation[0].name) == one(aws_cloudwatch_metric_alarm.demo_accounts[*].metric_name) &&
      one(aws_cloudwatch_metric_alarm.demo_accounts[*].alarm_actions) == toset(["arn:aws:sns:us-east-1:123456789012:evergreen-alerts-production"]) &&
      contains(local.alarms, "evergreen-production-demo-accounts")
    )
    error_message = "Somebody has to hear about it when visitors can't start a demo."
  }
}

run "production_has_burn_rate_alarms" {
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

run "every_trigger_uses_the_alias" {
  command = apply

  assert {
    condition = [
      for trigger in [aws_lambda_event_source_mapping.events, aws_lambda_event_source_mapping.messages, aws_lambda_event_source_mapping.questions] : trigger.function_name
    ] == [module.processor.arn, module.publisher.arn, module.assistant.arn]
    error_message = "Every queue and stream has to start the alias of its function."
  }

  assert {
    condition     = alltrue([for function in values(local.functions) : endswith(function.arn, ":live")])
    error_message = "The ARN of every function has to end with its alias."
  }

  assert {
    condition     = local.watcher_arn == module.watcher.arn
    error_message = "The wake-up schedules need the ARN of the watcher."
  }
}

run "a_failed_message_is_tried_again" {
  command = apply

  assert {
    condition     = aws_lambda_event_source_mapping.events.function_response_types == toset(["ReportBatchItemFailures"])
    error_message = "Without ReportBatchItemFailures, Lambda deletes the events that the processor couldn't apply."
  }

  assert {
    condition     = aws_lambda_event_source_mapping.messages.function_response_types == toset(["ReportBatchItemFailures"])
    error_message = "Without ReportBatchItemFailures, Lambda skips the messages that the publisher couldn't send."
  }
}

run "the_publisher_only_gets_messages" {
  command = apply

  assert {
    condition = jsondecode(one(one(aws_lambda_event_source_mapping.messages.filter_criteria).filter).pattern) == {
      dynamodb = { NewImage = { pk = { S = [{ prefix = "OUTBOX#" }] } } }
    }
    error_message = "The publisher can't read any other row of the table."
  }
}

run "messages_stay_hidden_while_a_function_works_on_them" {
  command = apply

  assert {
    condition     = module.events.visibility_timeout_seconds >= 6 * local.processor_timeout_seconds
    error_message = "AWS asks for six times the timeout of the function, so that Lambda can start it again after throttling."
  }

  assert {
    condition     = module.questions.visibility_timeout_seconds > local.assistant_timeout_seconds
    error_message = "A question can't come back while the assistant is still working on it."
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

run "workflow_data_is_encrypted_and_not_logged" {
  command = apply

  assert {
    condition     = one(aws_sfn_state_machine.late_payments.logging_configuration).include_execution_data == false
    error_message = "The logs can't have the data, because it has the tokens that continue a step."
  }

  assert {
    condition = (
      one(aws_sfn_state_machine.late_payments.encryption_configuration).type == "CUSTOMER_MANAGED_KMS_KEY" &&
      one(aws_sfn_state_machine.late_payments.encryption_configuration).kms_key_id == data.aws_kms_key.data.arn
    )
    error_message = "The data of a workflow has to be encrypted with the KMS key."
  }
}

run "listeners_ignore_events_of_the_workflow" {
  command = apply

  assert {
    condition = alltrue([
      for listener in ["notifier", "watcher"] :
      local.patterns[listener].detail.event.source == ["stripe", "reconciliation"]
    ])
    error_message = "The notifier and the watcher can't react to an event that the workflow made."
  }

  assert {
    condition     = local.patterns.refunder.detail.event == { source = ["evergreen"], type = ["refund.approved"] }
    error_message = "Only an approved refund can start the refunder."
  }
}

run "only_a_load_test_uses_the_fake_stripe" {
  command = apply

  assert {
    condition     = length(module.fake_stripe) + length(local.fake_stripe) + length(local.faults_settings) + length(local.faults_layer) == 0
    error_message = "Without a load test, there can't be a fake Stripe or any faults."
  }
}

run "a_load_test_uses_the_fake_stripe" {
  command   = apply
  state_key = "load_test"

  variables {
    environment = "pr-0"
    load_test   = { webhooks_per_second = 200, processors = 60, faults = true }
  }

  assert {
    condition     = keys(local.fake_stripe) == tolist(["FAKE_STRIPE_URL"])
    error_message = "The processor needs the URL of the fake Stripe."
  }

  assert {
    condition     = toset(keys(aws_iam_role_policy.faults)) == toset(["processor", "stripe", "webhook"])
    error_message = "Only these functions can read the faults."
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
    error_message = "A function can only read the faults of its own load test."
  }
}

run "only_a_preview_can_run_a_load_test" {
  command = plan

  variables {
    environment      = "staging"
    environment_type = "staging"
    load_test        = { webhooks_per_second = 200, processors = 60, faults = false }
  }

  expect_failures = [var.load_test]
}
