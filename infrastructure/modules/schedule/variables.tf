variable "account_id" {
  description = "AWS account that holds the schedule."
  type        = string
}

variable "name" {
  description = "Name of the schedule and its group."
  type        = string
}

variable "boundary" {
  description = "Name of the policy that caps what the schedule's role can ever do."
  type        = string
}

variable "function_name" {
  description = "Name of the function that the schedule starts."
  type        = string
}

variable "expression" {
  description = "When the function starts, in UTC, like \"cron(17 3 * * ? *)\"."
  type        = string
}
