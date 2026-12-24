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
  description = "Hashes of the secret that CloudFront sends to the API and of the next one. They only change after CloudFront uses the new secret everywhere."
  value       = [for secret in random_password.origin : nonsensitive(sha256(secret.result))]
  depends_on  = [aws_cloudfront_distribution.this]
}
