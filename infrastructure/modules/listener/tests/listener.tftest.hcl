mock_provider "aws" {
  mock_resource "aws_cloudwatch_event_rule" {
    defaults = {
      arn = "arn:aws:events:us-east-1:123456789012:rule/mock/mock"
    }
  }
}

variables {
  account_id   = "123456789012"
  name         = "evergreen-test-notifier"
  description  = "Writes the emails."
  bus_name     = "evergreen-test-billing"
  pattern      = "{\"source\":[\"evergreen.billing\"]}"
  failures_arn = "arn:aws:sqs:us-east-1:123456789012:evergreen-test-failures"

  function = {
    name  = "evergreen-test-notifier"
    alias = "live"
    arn   = "arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-notifier:live"
  }
}

run "the_events_of_the_bus_start_the_function" {
  command = apply

  assert {
    condition     = aws_cloudwatch_event_target.this.arn == var.function.arn
    error_message = "The rule has to start the function it was made for."
  }

  assert {
    condition = (
      aws_cloudwatch_event_rule.this.event_bus_name == "evergreen-test-billing" &&
      aws_cloudwatch_event_target.this.event_bus_name == "evergreen-test-billing" &&
      aws_cloudwatch_event_target.this.rule == aws_cloudwatch_event_rule.this.name
    )
    error_message = "A target on another bus than its rule never gets an event."
  }
}

run "only_this_rule_can_start_the_function" {
  command = apply

  assert {
    condition = alltrue([
      for permission in [aws_lambda_permission.this, aws_lambda_permission.live] :
      permission.principal == "events.amazonaws.com" && permission.source_arn == aws_cloudwatch_event_rule.this.arn
    ])
    error_message = "A rule of another bus or account can't start the function."
  }
}

run "an_event_is_kept_when_it_can_not_be_handled" {
  command = apply

  assert {
    condition     = one(aws_cloudwatch_event_target.this.dead_letter_config).arn == var.failures_arn
    error_message = "What the rule couldn't deliver has to be kept."
  }

  assert {
    condition = alltrue([
      for config in [aws_lambda_function_event_invoke_config.this, aws_lambda_function_event_invoke_config.live] :
      one(one(config.destination_config).on_failure).destination == var.failures_arn
    ])
    error_message = "What the function couldn't handle has to be kept."
  }

  assert {
    condition     = aws_lambda_permission.live.qualifier == "live" && aws_lambda_function_event_invoke_config.live.qualifier == "live"
    error_message = "The rule starts the alias, so the alias needs both."
  }
}

run "the_name_and_the_arn_match" {
  command = apply

  assert {
    condition     = output.rule_arn == "arn:aws:events:us-east-1:123456789012:rule/${aws_cloudwatch_event_rule.this.event_bus_name}/${aws_cloudwatch_event_rule.this.name}"
    error_message = "The ARN in the policy of the queue has to be the ARN of the rule."
  }
}
