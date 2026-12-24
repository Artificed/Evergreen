variable "account_id" {
  description = "AWS account that holds the functions."
  type        = string
}

variable "name" {
  description = "Name of the CodeDeploy application, its role and its alarm."
  type        = string
}

variable "boundary" {
  description = "Name of the permissions boundary of the role."
  type        = string
}

variable "functions" {
  description = "Names of the functions by deployment group."
  type        = map(string)
}

variable "release" {
  description = "Commit that the new versions were built from."
  type        = string
}

variable "step_by_step" {
  description = "Whether a release gets 10% of the traffic for 5 minutes before it gets the rest."
  type        = bool
}

variable "namespace" {
  description = "Namespace of the metric that counts the errors of each release."
  type        = string
}

variable "runbook_url" {
  description = "Link to the runbook of the alarm."
  type        = string
}
