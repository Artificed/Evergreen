variable "account_id" {
  description = "AWS account that holds the table."
  type        = string
}

variable "name" {
  description = "Name of the table."
  type        = string
}

variable "key_arn" {
  description = "ARN of the KMS key that encrypts the table."
  type        = string
}

variable "protected" {
  description = "Keeps the table from being deleted, and lets it be restored to any second of the last 35 days."
  type        = bool
}
