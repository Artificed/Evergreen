module "evergreen" {
  source = "../../modules/evergreen"

  providers = {
    aws          = aws
    aws.untagged = aws.untagged
  }

  account_id         = var.account_id
  environment        = "production"
  artifacts          = var.artifacts
  release            = var.release
  log_retention_days = 365
}
