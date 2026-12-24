provider "aws" {
  region                      = "us-east-1"
  access_key                  = "none"
  secret_key                  = "none"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
}

variables {
  account_id        = "123456789012"
  environments      = ["preview", "staging", "production"]
  github_repository = "owner@7/evergreen@42"
  budget_email      = "owner@example.com"
}

run "every_policy_is_small_enough_for_aws" {
  command = plan

  assert {
    condition = alltrue([
      for policy in concat(
        values(data.aws_iam_policy_document.deploy_firewall),
        values(data.aws_iam_policy_document.deploy_monitoring),
        values(data.aws_iam_policy_document.deploy_rollouts),
        values(data.aws_iam_policy_document.deploy_site),
        values(data.aws_iam_policy_document.deploy_workflows),
        values(data.aws_iam_policy_document.environment_boundary),
      ) : length(policy.minified_json) <= 6144
    ])
    error_message = "A managed policy can have 6,144 characters."
  }

  assert {
    condition     = alltrue([for policy in data.aws_iam_policy_document.deploy : length(policy.minified_json) <= 10240])
    error_message = "The inline policies of a role can have 10,240 characters together."
  }

  assert {
    condition     = length(data.aws_iam_policy_document.load_test[0].minified_json) <= 10240
    error_message = "The inline policies of a role can have 10,240 characters together."
  }

  assert {
    condition     = length(data.aws_iam_policy_document.drift.minified_json) + length(data.aws_iam_policy_document.drift_site.minified_json) <= 10240
    error_message = "The inline policies of a role can have 10,240 characters together."
  }

  assert {
    condition     = alltrue([for policy in concat(values(aws_iam_policy.deploy_firewall), values(aws_iam_policy.deploy_rollouts), values(aws_iam_policy.deploy_site), [aws_iam_role_policy.drift_site]) : policy.policy != ""])
    error_message = "A plan has to show every policy in full, so their ARNs can't come from new resources."
  }
}
