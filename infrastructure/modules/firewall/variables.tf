variable "name" {
  description = "Name of the firewall."
  type        = string
}

variable "requests_per_address" {
  description = "Requests that one address can send in 5 minutes before it gets blocked. An open page sends about 300."
  type        = number
  default     = 2000
}
