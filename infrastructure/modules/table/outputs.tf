output "name" {
  description = "Name of the table."
  value       = aws_dynamodb_table.this.name
}

output "arn" {
  description = "ARN of the table, already known before the table exists."
  value       = "arn:aws:dynamodb:us-east-1:${var.account_id}:table/${var.name}"
}

output "stream_arn" {
  description = "ARN of the stream with every change, if there is one. It ends with the moment the stream was made."
  value       = aws_dynamodb_table.this.stream_arn
}
