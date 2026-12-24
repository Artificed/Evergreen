variable "account_id" {
  description = "AWS account that holds the schedule."
  type        = string
}

variable "name" {
  description = "Name of the schedule and its group."
  type        = string
}

variable "boundary" {
  description = "Name of the permissions boundary of the schedule's role."
  type        = string
}

variable "function_arn" {
  description = "ARN of the function with its alias."
  type        = string
}

variable "expression" {
  description = "When the function starts, in UTC, like \"cron(17 3 * * ? *)\"."
  type        = string
}
