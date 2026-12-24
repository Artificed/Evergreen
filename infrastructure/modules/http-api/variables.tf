variable "name" {
  description = "Name of the API and its log group."
  type        = string
}

variable "functions" {
  description = "Functions behind the API and the routes each one answers, like \"GET /v1/hello\". A route accepts the access tokens of its roles, and one without a role needs no token. Each route accepts this many requests per second, and this many at the same moment."
  type = map(object({
    name       = string
    alias      = string
    invoke_arn = string
    routes = map(object({
      roles               = list(string)
      requests_per_second = number
      burst               = number
    }))
  }))
}

variable "login" {
  description = "Who makes the access tokens, the client that each role signs in with, and the scope that only the access tokens of this role have."
  type = object({
    issuer     = string
    client_ids = map(string)
    scopes     = map(string)
  })
}

variable "log_retention_days" {
  description = "Days to keep the access logs."
  type        = number
}
