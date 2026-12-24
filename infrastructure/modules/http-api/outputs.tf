output "id" {
  description = "ID of the API."
  value       = aws_apigatewayv2_api.this.id
}

output "url" {
  description = "Address of the API."
  value       = aws_apigatewayv2_api.this.api_endpoint
}

output "access_log_name" {
  description = "Name of the log group with one line for each request."
  value       = aws_cloudwatch_log_group.access.name
}
