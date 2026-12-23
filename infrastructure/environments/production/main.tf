module "evergreen" {
  source = "../../modules/evergreen"

  providers = {
    aws          = aws
    aws.untagged = aws.untagged
  }

  account_id         = var.account_id
  environment        = "production"
  environment_type   = "production"
  artifacts          = var.artifacts
  release            = var.release
  page_url           = "https://github.com/Artificed/Evergreen"
  log_retention_days = 365
}
