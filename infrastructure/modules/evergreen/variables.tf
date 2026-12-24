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
  description = "Folder with the build: api.zip, functions.zip, drills.zip, libraries.zip, openapi.json and the edge folder."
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
  description = "Goes up by one to replace the secret that proves to the API that a request came through the site."
  type        = number
  default     = 1
}

variable "drill" {
  description = "Turns a preview into a copy for load and failure tests: a stand-in answers instead of Stripe, and the limits fit the test."
  type = object({
    webhooks_per_second = number
    processors          = number
    faults              = bool
  })
  default = null

  validation {
    condition     = var.drill == null || var.environment_type == "preview"
    error_message = "Only a preview can be used for a drill."
  }
}
