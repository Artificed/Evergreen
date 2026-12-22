terraform {
  required_version = "~> 1.17.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }

  backend "s3" {
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = {
      Project     = "evergreen"
      Environment = local.environment
      Owner       = "paul"
    }
  }
}

provider "aws" {
  alias               = "untagged"
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
}
