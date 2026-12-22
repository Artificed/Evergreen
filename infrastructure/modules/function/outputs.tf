output "name" {
  description = "Name of the function."
  value       = aws_lambda_function.this.function_name
}

output "invoke_arn" {
  description = "ARN that API Gateway calls the function with."
  value       = aws_lambda_function.this.invoke_arn
}
