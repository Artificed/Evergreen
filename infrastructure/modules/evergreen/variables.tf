variable "account_id" {
  description = "AWS account that holds the environment."
  type        = string
}

variable "environment" {
  description = "Name of the environment, like staging or pr-12."
  type        = string
}

variable "artifacts" {
  description = "Folder with the build: api.zip, libraries.zip and openapi.json."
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
