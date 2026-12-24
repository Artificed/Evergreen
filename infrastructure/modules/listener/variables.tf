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
  description = "Event pattern in JSON."
  type        = string
}

variable "function" {
  description = "Function that gets the events."
  type = object({
    name  = string
    alias = string
    arn   = string
  })
}

variable "failures_arn" {
  description = "ARN of the queue for events that the function couldn't handle."
  type        = string
}
