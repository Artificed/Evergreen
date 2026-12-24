output "pool_id" {
  description = "ID of the user pool."
  value       = aws_cognito_user_pool.this.id
}

output "client_ids" {
  description = "Client ID of each role."
  value = {
    guest    = aws_cognito_user_pool_client.api.id
    operator = aws_cognito_user_pool_client.operator.id
  }
}

output "scopes" {
  description = "Scope in the access tokens of each role."
  value = {
    guest    = "aws.cognito.signin.user.admin"
    operator = one(aws_cognito_resource_server.api.scope_identifiers)
  }
}

output "issuer" {
  description = "Issuer of the tokens."
  value       = "https://${aws_cognito_user_pool.this.endpoint}"
}

output "url" {
  description = "Address of the login page for operators."
  value       = "https://${aws_cognito_user_pool_domain.this.domain}.auth.us-east-1.amazoncognito.com"
}
