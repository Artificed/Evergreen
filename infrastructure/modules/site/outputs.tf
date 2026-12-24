output "url" {
  description = "Address of the site."
  value       = "https://${aws_cloudfront_distribution.this.domain_name}"
}

output "arn" {
  description = "ARN of the CloudFront distribution."
  value       = aws_cloudfront_distribution.this.arn
}

output "bucket" {
  description = "Bucket that holds the files of the page."
  value       = aws_s3_bucket.page.bucket
}

output "origin_secret_hashes" {
  description = "Hashes of the current and the next secret between CloudFront and the API."
  value       = [for secret in random_password.origin : nonsensitive(sha256(secret.result))]
  depends_on  = [aws_cloudfront_distribution.this]
}
