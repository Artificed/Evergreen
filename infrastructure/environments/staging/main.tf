module "evergreen" {
  source = "../../modules/evergreen"

  providers = {
    aws          = aws
    aws.untagged = aws.untagged
  }

  account_id         = var.account_id
  environment        = "staging"
  environment_type   = "staging"
  artifacts          = var.artifacts
  release            = var.release
  page_url           = "https://github.com/Artificed/Evergreen"
  log_retention_days = 30
}
