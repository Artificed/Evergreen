output "url" {
  description = "Address that messages are sent to."
  value       = aws_sqs_queue.this.url
}

output "arn" {
  description = "ARN of the queue, already known before the queue exists."
  value       = "arn:aws:sqs:us-east-1:${var.account_id}:${var.name}.fifo"
}
