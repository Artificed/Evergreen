output "url" {
  description = "Address of the API."
  value       = module.evergreen.url
}

output "release" {
  description = "Commit that is deployed."
  value       = var.release
}
