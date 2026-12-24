output "name" {
  description = "Name of the table."
  value       = aws_dynamodb_table.this.name
}

output "arn" {
  description = "ARN of the table."
  value       = "arn:aws:dynamodb:us-east-1:${var.account_id}:table/${var.name}"
}

output "lists_arn" {
  description = "ARN of the index for the lists."
  value       = "arn:aws:dynamodb:us-east-1:${var.account_id}:table/${var.name}/index/lists"
}

output "stream_arn" {
  description = "ARN of the stream, if there is one."
  value       = aws_dynamodb_table.this.stream_arn
}
