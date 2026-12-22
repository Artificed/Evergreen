variable "account_id" {
  description = "AWS account this is applied to."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "An AWS account ID has 12 digits."
  }
}

variable "environments" {
  description = "Environments that live in this account."
  type        = set(string)

  validation {
    condition     = length(setsubtract(var.environments, ["preview", "staging", "production"])) == 0
    error_message = "The environments are preview, staging and production."
  }
}

variable "github_repository" {
  description = "GitHub repository that may deploy, with the IDs that GitHub puts in its login token, like owner@123/name@456."
  type        = string

  validation {
    condition     = can(regex("^[^/@:*]+@[0-9]+/[^/@:*]+@[0-9]+$", var.github_repository))
    error_message = "Write both names with their IDs, like owner@123/name@456."
  }
}

variable "create_github_provider" {
  description = "Set to false when the account already has GitHub's OIDC provider, because it can only have one."
  type        = bool
  default     = true
}

variable "budget_email" {
  description = "Address that gets an email when the month's bill passes the budget."
  type        = string
  sensitive   = true
}

variable "alert_email" {
  description = "Address that gets an email when an alarm goes off. Nobody gets one when it's left out."
  type        = string
  default     = null
  sensitive   = true
}

variable "monthly_budget" {
  description = "Monthly budget for the whole account in US dollars."
  type        = number
  default     = 10
}
