variable "account_id" {
  description = "AWS account that holds the function."
  type        = string
}

variable "name" {
  description = "Name of the function, its role and its log group."
  type        = string
}

variable "boundary" {
  description = "Name of the policy that caps what the function's role can ever do."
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
  description = "Commit that the package was built from. The function adds it to every line of its logs."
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
  description = "Memory in MB. The CPU grows with it."
  type        = number
}

variable "timeout_seconds" {
  description = "Seconds before Lambda stops the function."
  type        = number
}

variable "environment_variables" {
  description = "Settings the function reads."
  type        = map(string)
}

variable "log_retention_days" {
  description = "Days to keep the logs."
  type        = number
}
