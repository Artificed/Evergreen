variable "name" {
  description = "Name of the firewall."
  type        = string
}

variable "login_paths" {
  description = "Addresses where a login starts, goes on or ends. Nobody has to be logged in there."
  type        = list(string)

  validation {
    condition     = length(var.login_paths) > 1
    error_message = "AWS WAF only accepts two or more conditions in a list."
  }
}

variable "logins_per_address" {
  description = "Requests to the login addresses that one address can send in 5 minutes. Everybody shares 5 a second there, so nobody can use them all up."
  type        = number
  default     = 100
}

variable "requests_per_address" {
  description = "Requests that one address can send in 5 minutes before it gets blocked. An open page sends about 300."
  type        = number
  default     = 2000
}
