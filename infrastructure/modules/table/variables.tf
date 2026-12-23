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

variable "sort_key" {
  description = "Whether a row is found by pk and sk together, or by pk alone."
  type        = bool
}

variable "stream" {
  description = "Whether every saved row also goes to a stream."
  type        = bool
}
