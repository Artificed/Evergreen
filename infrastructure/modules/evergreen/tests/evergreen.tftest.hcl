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
    condition     = one(aws_pricingplanmanager_subscription.site[*].resource_arns) == toset([module.site.arn, one(module.firewall[*].arn)])
    error_message = "A firewall outside of the plan has a monthly price."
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
      alarm.alarm_actions == toset(["arn:aws:sns:us-east-1:123456789012:evergreen-alerts-nonproduction"]) &&
      strcontains(alarm.alarm_description, "${local.alerts}#")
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
      one(aws_cloudwatch_metric_alarm.flood[*].dimensions) == tomap({ ApiId = module.http_api.id })
    )
    error_message = "The alarm has to count every request to the API, also the ones that don't come through the site."
  }
}

run "staging_is_measured_without_alerts" {
  command = apply

  variables {
    environment      = "staging"
    environment_type = "staging"
  }

  assert {
    condition     = alltrue([for objective in local.objectives : startswith(objective.promise, "${objective.goal * 100}% of the ")])
    error_message = "An alert can't promise something else than what is measured."
  }
}

run "one_dashboard_shows_everything" {
  command = apply

  variables {
    environment      = "production"
    environment_type = "production"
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

  assert {
    condition     = local.watcher_arn == module.watcher.arn
    error_message = "A schedule has to wake up the watcher of this environment."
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

run "the_workflow_keeps_its_tokens_to_itself" {
  command = apply

  assert {
    condition     = one(aws_sfn_state_machine.late_payments.logging_configuration).include_execution_data == false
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
    condition     = local.patterns.refunder.detail.event == { source = ["evergreen"], type = ["refund.approved"] }
    error_message = "Only the approval of a person sends money back."
  }
}

run "a_preview_works_with_the_real_stripe" {
  command = apply

  assert {
    condition     = length(module.stripe_stand_in) + length(local.stripe_stand_in) + length(local.faults_settings) + length(local.faults_layer) == 0
    error_message = "Only a drill can have a stand-in for Stripe."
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
