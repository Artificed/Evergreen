variable "account_id" {
  description = "AWS account that holds the queue."
  type        = string
}

variable "name" {
  description = "Name of the queue, without .fifo at the end."
  type        = string
}

variable "key_arn" {
  description = "ARN of the KMS key that encrypts the messages."
  type        = string
}

variable "visibility_timeout_seconds" {
  description = "Seconds that a message stays hidden while a function works on it."
  type        = number
}

variable "max_receive_count" {
  description = "How often a message is tried before it goes to the dead-letter queue."
  type        = number
  default     = 3
}

variable "alarm_topic_arns" {
  description = "SNS topics for the alarm of the dead-letter queue."
  type        = list(string)
}

variable "runbook_url" {
  description = "Link to the runbook of the alarm."
  type        = string
}
