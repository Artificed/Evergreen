output "state_bucket" {
  description = "Bucket that holds the Terraform state of every environment in this account."
  value       = aws_s3_bucket.state.id
}

output "deploy_roles" {
  description = "Role that GitHub Actions uses for each environment."
  value       = { for environment, role in aws_iam_role.deploy : environment => role.arn }
}
