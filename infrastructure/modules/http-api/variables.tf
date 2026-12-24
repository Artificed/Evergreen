variable "name" {
  description = "Name of the API and its log group."
  type        = string
}

variable "functions" {
  description = "Functions behind the API and their routes, like \"GET /v1/version\", with the roles and the limits of each one."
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
  description = "Issuer of the access tokens, and the client ID and the scope of each role."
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
