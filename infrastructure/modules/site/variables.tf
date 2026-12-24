variable "account_id" {
  description = "AWS account that holds the site."
  type        = string
}

variable "name" {
  description = "Name of the environment, like evergreen-staging."
  type        = string
}

variable "artifacts" {
  description = "Folder with the build."
  type        = string
}

variable "api_url" {
  description = "Address of the API that answers everything under /v1/."
  type        = string
}

variable "origin_secret_version" {
  description = "Raise it by one to replace the secret between CloudFront and the API."
  type        = number
  default     = 1
}

variable "firewall_arn" {
  description = "ARN of the firewall in front of the site, if there is one."
  type        = string
  default     = null
}

variable "protected" {
  description = "Whether the bucket has to be empty before it can be deleted."
  type        = bool
}
