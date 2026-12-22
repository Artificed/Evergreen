output "url" {
  description = "Address of the API."
  value       = aws_apigatewayv2_api.this.api_endpoint
}
