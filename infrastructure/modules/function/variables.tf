variable "account_id" {
  description = "AWS account that holds the function."
  type        = string
}

variable "name" {
  description = "Name of the function, its role and its log group."
  type        = string
}

variable "boundary" {
  description = "Name of the permissions boundary of the function's role."
  type        = string
}

variable "permissions" {
  description = "IAM policy with what the function may do, besides writing its own logs and traces."
  type        = string
  default     = null
}

variable "package" {
  description = "Path of the zip file with the function's code."
  type        = string
}

variable "release" {
  description = "Commit that the package was built from."
  type        = string
}

variable "handler" {
  description = "Python function that Lambda calls."
  type        = string
}

variable "layers" {
  description = "ARNs of the layers with the shared libraries."
  type        = list(string)
}

variable "memory_mb" {
  description = "Memory in MB."
  type        = number
}

variable "timeout_seconds" {
  description = "Seconds before Lambda stops the function."
  type        = number
}

variable "environment_variables" {
  description = "Environment variables of the function."
  type        = map(string)
}

variable "log_retention_days" {
  description = "Days to keep the logs."
  type        = number
}
