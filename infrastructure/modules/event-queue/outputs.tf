output "url" {
  description = "URL of the queue."
  value       = aws_sqs_queue.this.url
}

output "dead_letters_url" {
  description = "URL of the dead-letter queue."
  value       = aws_sqs_queue.dead_letters.url
}

output "dead_letters_arn" {
  description = "ARN of the dead-letter queue."
  value       = "arn:aws:sqs:us-east-1:${var.account_id}:${var.name}-dead-letters.fifo"
}

output "max_tries" {
  description = "How often a message is tried before it goes to the dead-letter queue."
  value       = var.max_receive_count
}

output "visibility_timeout_seconds" {
  description = "Seconds that a message stays hidden while a function works on it."
  value       = aws_sqs_queue.this.visibility_timeout_seconds
}

output "alarm" {
  description = "Name of the alarm of the dead-letter queue, if there is one."
  value       = one(aws_cloudwatch_metric_alarm.dead_letters[*].alarm_name)
}

output "arn" {
  description = "ARN of the queue."
  value       = "arn:aws:sqs:us-east-1:${var.account_id}:${var.name}.fifo"
}
