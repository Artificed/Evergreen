variable "name" {
  description = "Name of the API and its log group."
  type        = string
}

variable "functions" {
  description = "Functions behind the API and the routes each one answers, like \"GET /v1/hello\". Each of those routes accepts this many requests per second, and this many at the same moment."
  type = map(object({
    name                = string
    invoke_arn          = string
    routes              = set(string)
    requests_per_second = number
    burst               = number
  }))
}

variable "log_retention_days" {
  description = "Days to keep the access logs."
  type        = number
}
