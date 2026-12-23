variable "name" {
  description = "Name of the user pool."
  type        = string
}

variable "protected" {
  description = "Keeps the user pool from being deleted."
  type        = bool
}

variable "operator_page" {
  description = "Address that the login page sends operators back to."
  type        = string
}
