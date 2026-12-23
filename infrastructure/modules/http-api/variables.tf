variable "name" {
  description = "Name of the API and its log group."
  type        = string
}

variable "functions" {
  description = "Functions behind the API and the routes each one answers, like \"GET /v1/hello\". A public route needs no access token. Each route accepts this many requests per second, and this many at the same moment."
  type = map(object({
    name       = string
    invoke_arn = string
    routes = map(object({
      public              = bool
      requests_per_second = number
      burst               = number
    }))
  }))
}

variable "login" {
  description = "Who makes the access tokens, the client they are made for, and the scope that only an access token has."
  type = object({
    issuer    = string
    client_id = string
    scope     = string
  })
}

variable "log_retention_days" {
  description = "Days to keep the access logs."
  type        = number
}
