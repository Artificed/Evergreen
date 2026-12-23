variable "account_id" {
  description = "AWS account that holds the environment."
  type        = string
}

variable "artifacts" {
  description = "Folder with the build: api.zip, functions.zip, libraries.zip, openapi.json and the edge folder."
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
