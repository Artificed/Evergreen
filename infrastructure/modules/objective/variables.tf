variable "name" {
  description = "Name of the objective. The names of its alarms start with it."
  type        = string
}

variable "promise" {
  description = "What the objective promises, as the start of a sentence without its full stop."
  type        = string
}

variable "goal" {
  description = "Share of all events that have to be good, like 0.999."
  type        = number

  validation {
    condition     = var.goal > 0 && var.goal < 1
    error_message = "The goal is a share between 0 and 1. Nothing can promise 100%, because then there'd be no budget for errors."
  }
}

variable "namespace" {
  description = "Namespace of the metric."
  type        = string
}

variable "metric" {
  description = "Name of the metric. A good event counts as 1 and a bad one as 0, so its average is the share of good events."
  type        = string
}

variable "log_group_name" {
  description = "Log that has one line for each event."
  type        = string
}

variable "good" {
  description = "Pattern of the lines that keep the promise."
  type        = string
}

variable "bad" {
  description = "Pattern of the lines that break it."
  type        = string
}

variable "alarms" {
  description = "Whether somebody is told when the error budget is used up too fast."
  type        = bool
}

variable "alarm_topic_arns" {
  description = "SNS topics that get the alerts."
  type        = list(string)
}

variable "runbook_url" {
  description = "Address of the page that explains what to do when an alarm goes off."
  type        = string
}
