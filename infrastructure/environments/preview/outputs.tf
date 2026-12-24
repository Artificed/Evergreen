output "url" {
  description = "Address of the site."
  value       = module.evergreen.url
}

output "api_url" {
  description = "Address of API Gateway, where Stripe sends its webhooks."
  value       = module.evergreen.api_url
}

output "page_bucket" {
  description = "Bucket that holds the files of the page."
  value       = module.evergreen.page_bucket
}

output "release" {
  description = "Commit that is deployed."
  value       = var.release
}

output "rollout" {
  description = "What the pipeline needs to shift the traffic to this release."
  value       = module.evergreen.rollout
}
