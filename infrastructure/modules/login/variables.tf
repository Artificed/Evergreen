variable "name" {
  description = "Name of the user pool."
  type        = string
}

variable "protected" {
  description = "Keeps the user pool from being deleted."
  type        = bool
}
