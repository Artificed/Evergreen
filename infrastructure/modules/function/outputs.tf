output "name" {
  description = "Name of the function."
  value       = aws_lambda_function.this.function_name
}

output "alias" {
  description = "Alias of the version that gets the traffic."
  value       = aws_lambda_alias.live.name
}

output "arn" {
  description = "ARN of the function with its alias."
  value       = "arn:aws:lambda:us-east-1:${var.account_id}:function:${var.name}:${aws_lambda_alias.live.name}"
}

output "invoke_arn" {
  description = "ARN that API Gateway calls the function with."
  value       = aws_lambda_alias.live.invoke_arn
}

output "version" {
  description = "Version that this release published."
  value       = aws_lambda_function.this.version
}
