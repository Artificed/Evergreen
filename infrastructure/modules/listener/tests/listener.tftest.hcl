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

run "only_this_rule_can_start_the_function" {
  command = apply

  assert {
    condition = alltrue([
      for permission in [aws_lambda_permission.this, aws_lambda_permission.live] :
      permission.principal == "events.amazonaws.com" && permission.source_arn == aws_cloudwatch_event_rule.this.arn
    ])
    error_message = "Both permissions have to name the ARN of the rule."
  }
}

run "the_name_and_the_arn_match" {
  command = apply

  assert {
    condition     = output.rule_arn == "arn:aws:events:us-east-1:123456789012:rule/${aws_cloudwatch_event_rule.this.event_bus_name}/${aws_cloudwatch_event_rule.this.name}"
    error_message = "The output has to be the ARN of the rule."
  }
}
