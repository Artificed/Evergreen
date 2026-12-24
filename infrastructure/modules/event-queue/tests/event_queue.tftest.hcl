mock_provider "aws" {
  override_resource {
    target = aws_sqs_queue.this
    values = {
      arn = "arn:aws:sqs:us-east-1:123456789012:evergreen-test-events.fifo"
    }
  }

  override_resource {
    target = aws_sqs_queue.dead_letters
    values = {
      arn = "arn:aws:sqs:us-east-1:123456789012:evergreen-test-events-dead-letters.fifo"
    }
  }
}

variables {
  account_id                 = "123456789012"
  name                       = "evergreen-test-events"
  key_arn                    = "arn:aws:kms:us-east-1:123456789012:key/mock"
  visibility_timeout_seconds = 180
  most_tries                 = 100
  alarm_topic_arns           = ["arn:aws:sns:us-east-1:123456789012:evergreen-alerts-test"]
  runbook_url                = "https://example.com/runbook"
}

run "a_message_moves_to_the_dead_letter_queue_after_its_last_try" {
  command = apply

  assert {
    condition = jsondecode(aws_sqs_queue.this.redrive_policy) == {
      deadLetterTargetArn = aws_sqs_queue.dead_letters.arn
      maxReceiveCount     = 100
    }
    error_message = "The last failed try has to move the message to the dead-letter queue."
  }

  assert {
    condition     = jsondecode(aws_sqs_queue_redrive_allow_policy.dead_letters.redrive_allow_policy).sourceQueueArns == [aws_sqs_queue.this.arn]
    error_message = "No other queue can use this dead-letter queue."
  }

  assert {
    condition     = jsondecode(aws_sqs_queue.this.redrive_allow_policy) == { redrivePermission = "denyAll" }
    error_message = "By default, every queue of the account can put its failed messages into the queue."
  }
}

run "customers_do_not_wait_for_each_other" {
  command = apply

  assert {
    condition = alltrue([
      for queue in [aws_sqs_queue.this, aws_sqs_queue.dead_letters] :
      queue.fifo_queue && queue.fifo_throughput_limit == "perMessageGroupId" && queue.deduplication_scope == "messageGroup"
    ])
    error_message = "Order, limits and duplicates have to count for each customer on their own."
  }
}

run "one_message_is_enough_for_an_alert" {
  command = apply

  assert {
    condition = (
      aws_cloudwatch_metric_alarm.dead_letters[0].dimensions.QueueName == aws_sqs_queue.dead_letters.name &&
      aws_cloudwatch_metric_alarm.dead_letters[0].comparison_operator == "GreaterThanThreshold" &&
      aws_cloudwatch_metric_alarm.dead_letters[0].threshold == 0 &&
      aws_cloudwatch_metric_alarm.dead_letters[0].alarm_actions == toset(var.alarm_topic_arns)
    )
    error_message = "The first message in the dead-letter queue has to send an alert."
  }

  assert {
    condition     = strcontains(aws_cloudwatch_metric_alarm.dead_letters[0].alarm_description, var.runbook_url)
    error_message = "Every alert needs a link to its runbook."
  }
}

run "nobody_pays_for_an_alarm_that_tells_nobody" {
  command = apply

  variables {
    alarm_topic_arns = []
  }

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.dead_letters) == 0
    error_message = "An alarm without a topic has a price and no use."
  }
}

run "messages_are_encrypted_and_kept_as_long_as_possible" {
  command = apply

  assert {
    condition = alltrue([
      for queue in [aws_sqs_queue.this, aws_sqs_queue.dead_letters] :
      queue.kms_master_key_id == var.key_arn && queue.message_retention_seconds == 1209600
    ])
    error_message = "Both queues need our own key and the longest retention that SQS has."
  }
}

run "the_name_and_the_arn_match" {
  command = apply

  assert {
    condition     = output.arn == "arn:aws:sqs:us-east-1:123456789012:${aws_sqs_queue.this.name}"
    error_message = "The ARN in the policies has to be the ARN of the queue."
  }
}
