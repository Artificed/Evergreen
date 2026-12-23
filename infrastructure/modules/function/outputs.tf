output "name" {
  description = "Name of the function."
  value       = aws_lambda_function.this.function_name
}

output "arn" {
  description = "ARN of the function, already known before the function exists."
  value       = "arn:aws:lambda:us-east-1:${var.account_id}:function:${var.name}"
}

output "invoke_arn" {
  description = "ARN that API Gateway calls the function with."
  value       = aws_lambda_function.this.invoke_arn
}
