variable "account_id" {
  description = "AWS account that holds the site."
  type        = string
}

variable "name" {
  description = "Name of the environment, like evergreen-staging. The bucket and the functions start with it."
  type        = string
}

variable "artifacts" {
  description = "Folder with the build. The functions and the headers are in its edge folder."
  type        = string
}

variable "api_url" {
  description = "Address of the API that answers everything under /v1/."
  type        = string
}

variable "origin_secret_version" {
  description = "Goes up by one to replace the secret that CloudFront sends to the API."
  type        = number
  default     = 1
}

variable "firewall_arn" {
  description = "Firewall in front of the site. There is none when it's left out."
  type        = string
  default     = null
}

variable "protected" {
  description = "Whether the bucket has to be empty before it can be deleted."
  type        = bool
}
