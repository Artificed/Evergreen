output "state_bucket" {
  description = "Bucket that holds the Terraform state of every environment in this account."
  value       = aws_s3_bucket.state.id
}
