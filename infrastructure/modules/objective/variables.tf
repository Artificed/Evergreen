variable "name" {
  description = "Name of the objective and prefix of its alarms."
  type        = string
}

variable "description" {
  description = "The objective in words, like \"99.9% of the valid webhooks get a 200\"."
  type        = string
}

variable "target" {
  description = "Share of all events that have to be good, like 0.999."
  type        = number

  validation {
    condition     = var.target > 0 && var.target < 1
    error_message = "The target has to be above 0 and below 1."
  }
}

variable "namespace" {
  description = "Namespace of the metric."
  type        = string
}

variable "metric" {
  description = "Name of the metric, which is 1 for a good event and 0 for a bad one."
  type        = string
}

variable "log_group_name" {
  description = "Log that has one line for each event."
  type        = string
}

variable "good_pattern" {
  description = "Filter pattern of the good events."
  type        = string
}

variable "bad_pattern" {
  description = "Filter pattern of the bad events."
  type        = string
}

variable "alarms" {
  description = "Whether to create the burn rate alarms."
  type        = bool
}

variable "alarm_topic_arns" {
  description = "SNS topics that get the alerts."
  type        = list(string)
}

variable "runbook_url" {
  description = "Link to the runbook of the alarms."
  type        = string
}
