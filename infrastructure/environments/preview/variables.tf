variable "account_id" {
  description = "AWS account that holds the environment."
  type        = string
}

variable "artifacts" {
  description = "Folder with the build: api.zip, functions.zip, drills.zip, libraries.zip, openapi.json and the edge folder."
  type        = string
}

variable "release" {
  description = "Commit that the build was made from."
  type        = string
}

variable "pull_request" {
  description = "Number of the pull request this preview belongs to."
  type        = number
}

variable "drill" {
  description = "Turns a preview into a copy for load and failure tests: a stand-in answers instead of Stripe, and the limits fit the test."
  type = object({
    webhooks_per_second = number
    processors          = number
    faults              = bool
  })
  default = null
}
