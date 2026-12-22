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

variable "github_repository_id" {
  description = "Numeric ID of the GitHub repository that may deploy. It stays the same when the repository is renamed."
  type        = string

  validation {
    condition     = can(regex("^[0-9]+$", var.github_repository_id))
    error_message = "Use the numeric repository ID, not its name."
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

variable "monthly_budget" {
  description = "Monthly budget for the whole account in US dollars."
  type        = number
  default     = 10
}
