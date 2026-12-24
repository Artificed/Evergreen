variable "account_id" {
  description = "AWS account that holds the rule."
  type        = string
}

variable "name" {
  description = "Name of the rule."
  type        = string
}

variable "description" {
  description = "What the function does with the events."
  type        = string
}

variable "bus_name" {
  description = "Name of the event bus that the function listens to."
  type        = string
}

variable "pattern" {
  description = "Event pattern in JSON that decides which events start the function."
  type        = string
}

variable "function" {
  description = "Function that gets the events, and the alias that leads to its version with the traffic."
  type = object({
    name  = string
    alias = string
    arn   = string
  })
}

variable "failures_arn" {
  description = "ARN of the queue that keeps the events the function couldn't handle."
  type        = string
}
