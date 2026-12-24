variable "account_id" {
  description = "AWS account that holds the functions."
  type        = string
}

variable "name" {
  description = "Name of the CodeDeploy application, its role and its alarm."
  type        = string
}

variable "boundary" {
  description = "Name of the policy that caps what the role can ever do."
  type        = string
}

variable "functions" {
  description = "Names of the functions that get a new version with every release, by the name of their deployment group."
  type        = map(string)
}

variable "release" {
  description = "Commit that the new versions were built from. The alarm only counts the errors of this release."
  type        = string
}

variable "step_by_step" {
  description = "Whether a release gets 10% of the traffic for 5 minutes and goes back when it logs an error. Without it, a release gets all the traffic at once."
  type        = bool
}

variable "namespace" {
  description = "Namespace of the metric that counts the errors of each release."
  type        = string
}

variable "runbook_url" {
  description = "Address of the page that explains what to do after a release went back."
  type        = string
}
