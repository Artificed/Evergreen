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
  description = "Whether the table has deletion protection and point-in-time recovery."
  type        = bool
}

variable "sort_key" {
  description = "Whether the table has a sort key."
  type        = bool
}

variable "listed_values" {
  description = "Attributes that the index for the lists copies from a row."
  type        = list(string)
  default     = []
}

variable "stream" {
  description = "Whether the table has a stream."
  type        = bool
}
