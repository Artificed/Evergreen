output "name" {
  description = "Name of the table."
  value       = aws_dynamodb_table.this.name
}

output "arn" {
  description = "ARN of the table, already known before the table exists."
  value       = "arn:aws:dynamodb:us-east-1:${var.account_id}:table/${var.name}"
}
