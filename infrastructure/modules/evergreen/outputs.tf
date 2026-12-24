output "url" {
  description = "Address of the site."
  value       = module.site.url
}

output "api_url" {
  description = "Address of API Gateway, where Stripe sends its webhooks."
  value       = module.http_api.url
}

output "page_bucket" {
  description = "Bucket that holds the files of the page."
  value       = module.site.bucket
}

output "rollout" {
  description = "What the pipeline needs to shift the traffic to this release: the CodeDeploy application, the alarm that stops it, and the new version of every function."
  value = {
    application = module.rollout.application
    alarm       = module.rollout.alarm
    release     = var.release
    functions = {
      for group, function in local.functions : group => {
        name    = function.name
        alias   = function.alias
        version = function.version
      }
    }
  }
}
