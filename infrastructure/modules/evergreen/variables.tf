variable "account_id" {
  description = "AWS account that holds the environment."
  type        = string
}

variable "environment" {
  description = "Name of the environment, like staging or pr-12."
  type        = string
}

variable "environment_type" {
  description = "Type of the environment: preview, staging or production."
  type        = string

  validation {
    condition     = contains(["preview", "staging", "production"], var.environment_type)
    error_message = "The types are preview, staging and production."
  }
}

variable "artifacts" {
  description = "Folder with the build: api.zip, functions.zip, libraries.zip, load-test.zip, openapi.json and the edge folder."
  type        = string
}

variable "release" {
  description = "Commit that the build was made from."
  type        = string
}

variable "log_retention_days" {
  description = "Days to keep the logs."
  type        = number
}

variable "origin_secret_version" {
  description = "Raise it by one to replace the secret between CloudFront and the API."
  type        = number
  default     = 1
}

variable "load_test" {
  description = "Settings of a load test, which runs against a fake Stripe."
  type = object({
    webhooks_per_second = number
    processors          = number
    faults              = bool
  })
  default = null

  validation {
    condition     = var.load_test == null || var.environment_type == "preview"
    error_message = "Only a preview can run a load test."
  }
}
