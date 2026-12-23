locals {
  environment = "pr-${var.pull_request}"
}

module "evergreen" {
  source = "../../modules/evergreen"

  providers = {
    aws          = aws
    aws.untagged = aws.untagged
  }

  account_id         = var.account_id
  environment        = local.environment
  environment_type   = "preview"
  artifacts          = var.artifacts
  release            = var.release
  page_url           = "https://github.com/Artificed/Evergreen"
  log_retention_days = 3
}
