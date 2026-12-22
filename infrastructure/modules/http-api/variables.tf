variable "name" {
  description = "Name of the API and its log group."
  type        = string
}

variable "functions" {
  description = "Functions behind the API and the routes each one answers, like \"GET /v1/hello\"."
  type = map(object({
    name       = string
    invoke_arn = string
    routes     = set(string)
  }))
}

variable "requests_per_second" {
  description = "Requests per second that each route accepts."
  type        = number
}

variable "burst" {
  description = "Requests that a route accepts at the same moment."
  type        = number
}

variable "log_retention_days" {
  description = "Days to keep the access logs."
  type        = number
}
