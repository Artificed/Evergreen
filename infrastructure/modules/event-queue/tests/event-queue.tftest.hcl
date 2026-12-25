mock_provider "aws" {}

variables {
  account_id                 = "123456789012"
  name                       = "evergreen-test-events"
  key_arn                    = "arn:aws:kms:us-east-1:123456789012:key/mock"
  visibility_timeout_seconds = 180
  alarm_topic_arns           = ["arn:aws:sns:us-east-1:123456789012:evergreen-alerts-test"]
  runbook_url                = "https://example.com/runbook"
}

run "the_name_and_the_arn_match" {
  command = apply

  assert {
    condition     = output.arn == "arn:aws:sqs:us-east-1:123456789012:${aws_sqs_queue.this.name}"
    error_message = "The output has to be the ARN of the queue."
  }
}
