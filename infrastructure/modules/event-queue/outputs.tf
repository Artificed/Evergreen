output "url" {
  description = "Address that messages are sent to."
  value       = aws_sqs_queue.this.url
}

output "dead_letters_url" {
  description = "Address of the dead-letter queue."
  value       = aws_sqs_queue.dead_letters.url
}

output "dead_letters_arn" {
  description = "ARN of the dead-letter queue, already known before the queue exists."
  value       = "arn:aws:sqs:us-east-1:${var.account_id}:${var.name}-dead-letters.fifo"
}

output "most_tries" {
  description = "How often a message is tried before it goes to the dead-letter queue."
  value       = local.most_tries
}

output "alarm" {
  description = "Name of the alarm for messages in the dead-letter queue, if somebody gets its alerts."
  value       = one(aws_cloudwatch_metric_alarm.dead_letters[*].alarm_name)
}

output "arn" {
  description = "ARN of the queue, already known before the queue exists."
  value       = "arn:aws:sqs:us-east-1:${var.account_id}:${var.name}.fifo"
}
