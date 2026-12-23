variable "account_id" {
  description = "AWS account that holds the environment."
  type        = string
}

variable "environment" {
  description = "Name of the environment, like staging or pr-12."
  type        = string
}

variable "environment_type" {
  description = "Whether it's a preview, staging or production. All previews share the key, the signing secret and the permissions boundary of their type."
  type        = string

  validation {
    condition     = contains(["preview", "staging", "production"], var.environment_type)
    error_message = "The types are preview, staging and production."
  }
}

variable "artifacts" {
  description = "Folder with the build: api.zip, functions.zip, libraries.zip and openapi.json."
  type        = string
}

variable "release" {
  description = "Commit that the build was made from."
  type        = string
}

variable "page_url" {
  description = "Address that Stripe sends a customer back to."
  type        = string
}

variable "log_retention_days" {
  description = "Days to keep the logs."
  type        = number
}
