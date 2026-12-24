variable "name" {
  description = "Name of the firewall."
  type        = string
}

variable "requests_per_address" {
  description = "Requests that one address can send in 5 minutes before it gets blocked. An open page sends about 300."
  type        = number
  default     = 2000
}

variable "requests_to_one_path" {
  description = "Requests that one address can send to the same path in 5 minutes. A login route takes 1,500 from everybody together, so nobody can use them all up. A busy page asks for /v1/me 150 times."
  type        = number
  default     = 500
}
