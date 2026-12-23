output "pool_id" {
  description = "ID of the user pool. AWS picks a random one."
  value       = aws_cognito_user_pool.this.id
}

output "client_id" {
  description = "ID that the API signs its users in with."
  value       = aws_cognito_user_pool_client.api.id
}

output "issuer" {
  description = "Address in every token that says which user pool made it."
  value       = "https://${aws_cognito_user_pool.this.endpoint}"
}

output "scope" {
  description = "Scope that Cognito puts in every access token of a user who signed in through its API. An ID token has no scope."
  value       = "aws.cognito.signin.user.admin"
}
