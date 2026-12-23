output "pool_id" {
  description = "ID of the user pool. AWS picks a random one."
  value       = aws_cognito_user_pool.this.id
}

output "client_ids" {
  description = "ID of the client that each role signs in with."
  value = {
    guest    = aws_cognito_user_pool_client.api.id
    operator = aws_cognito_user_pool_client.operator.id
  }
}

output "scopes" {
  description = "Scope in the access tokens of each role. Cognito puts the one for guests in every token of a user who signed in through its API. An ID token has no scope."
  value = {
    guest    = "aws.cognito.signin.user.admin"
    operator = one(aws_cognito_resource_server.api.scope_identifiers)
  }
}

output "issuer" {
  description = "Address in every token that says which user pool made it."
  value       = "https://${aws_cognito_user_pool.this.endpoint}"
}

output "url" {
  description = "Address of the login page for operators."
  value       = "https://${aws_cognito_user_pool_domain.this.domain}.auth.us-east-1.amazoncognito.com"
}

output "client_id" {
  description = "ID that the API signs its users in with."
  value       = aws_cognito_user_pool_client.api.id
}

output "scope" {
  description = "Scope that Cognito puts in every access token of a user who signed in through its API. An ID token has no scope."
  value       = "aws.cognito.signin.user.admin"
}
