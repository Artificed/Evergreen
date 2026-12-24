output "name" {
  description = "Name of the function."
  value       = aws_lambda_function.this.function_name
}

output "alias" {
  description = "Name that leads to the version with the traffic. Everything that starts the function has to use it."
  value       = aws_lambda_alias.live.name
}

output "arn" {
  description = "ARN with the alias, already known before the function exists."
  value       = "arn:aws:lambda:us-east-1:${var.account_id}:function:${var.name}:${aws_lambda_alias.live.name}"
}

output "invoke_arn" {
  description = "ARN with the alias that API Gateway calls the function with."
  value       = aws_lambda_alias.live.invoke_arn
}

output "version" {
  description = "Version that this release published."
  value       = aws_lambda_function.this.version
}
