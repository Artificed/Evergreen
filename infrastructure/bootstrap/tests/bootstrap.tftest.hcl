mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{}"
    }
  }

  mock_resource "aws_kms_key" {
    defaults = {
      arn    = "arn:aws:kms:us-east-1:123456789012:key/mock"
      key_id = "mock"
    }
  }

  mock_resource "aws_kms_alias" {
    defaults = {
      arn = "arn:aws:kms:us-east-1:123456789012:alias/mock"
    }
  }

  mock_resource "aws_sns_topic" {
    defaults = {
      arn = "arn:aws:sns:us-east-1:123456789012:mock"
    }
  }
}

variables {
  account_id        = "123456789012"
  environments      = ["preview", "staging", "production"]
  github_repository = "owner@7/evergreen@42"
  budget_email      = "owner@example.com"
}

run "only_this_repository_can_deploy" {
  command = apply

  assert {
    condition = alltrue([
      for environment, trust in data.aws_iam_policy_document.deploy_trust : contains([
        for condition in trust.statement[0].condition :
        "${condition.test} ${condition.variable} ${one(condition.values)}"
      ], "StringEquals token.actions.githubusercontent.com:sub repo:owner@7/evergreen@42:environment:${environment}")
    ])
    error_message = "Every deploy role has to check the exact repository and environment."
  }
}

run "staging_and_production_only_deploy_from_main" {
  command = apply

  assert {
    condition = alltrue([
      for environment in ["staging", "production"] : contains([
        for condition in data.aws_iam_policy_document.deploy_trust[environment].statement[0].condition :
        "${condition.variable} ${one(condition.values)}"
      ], "token.actions.githubusercontent.com:ref refs/heads/main")
    ])
    error_message = "A branch can't be allowed to deploy to staging or production."
  }
}

run "roles_can_only_be_changed_inside_the_boundary" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for policy in data.aws_iam_policy_document.deploy : [
        for statement in policy.statement :
        length(statement.condition) == 1 && one(statement.condition[*].variable) == "iam:PermissionsBoundary"
        if length(setintersection(statement.actions, ["iam:CreateRole", "iam:PutRolePolicy", "iam:PutRolePermissionsBoundary", "iam:AttachRolePolicy"])) > 0
      ]
    ]))
    error_message = "Creating a role or its policy has to require the permissions boundary."
  }

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy : environment => flatten([
        for statement in policy.statement : tolist(one(statement.condition).values) if statement.sid == "GrantOnlyInsideTheBoundary"
      ])
      } == {
      preview    = ["arn:aws:iam::123456789012:policy/evergreen-boundary-preview"]
      staging    = ["arn:aws:iam::123456789012:policy/evergreen-boundary-staging"]
      production = ["arn:aws:iam::123456789012:policy/evergreen-boundary-production"]
    }
    error_message = "An environment can only give out its own boundary."
  }
}

run "previews_and_staging_share_one_key" {
  command = apply

  assert {
    condition     = toset(keys(aws_kms_key.data)) == toset(["nonproduction", "production"])
    error_message = "Every key has a monthly price, so there can only be two."
  }
}

run "an_account_without_production_has_one_key" {
  command   = apply
  state_key = "without_production"

  variables {
    environments = ["preview", "staging"]
  }

  assert {
    condition     = keys(aws_kms_key.data) == ["nonproduction"]
    error_message = "Only the keys of the environments in this account are needed."
  }
}

run "every_environment_starts_with_a_secret_that_nobody_knows" {
  command = apply

  assert {
    condition = {
      for environment, secret in aws_ssm_parameter.webhook_secret : environment => [secret.name, secret.type, secret.key_id]
      } == {
      preview    = ["/evergreen/preview/stripe/webhook-secret", "SecureString", "alias/evergreen-nonproduction"]
      staging    = ["/evergreen/staging/stripe/webhook-secret", "SecureString", "alias/evergreen-nonproduction"]
      production = ["/evergreen/production/stripe/webhook-secret", "SecureString", "alias/evergreen-production"]
    }
    error_message = "Every environment needs a secret that is encrypted with its own key."
  }

  assert {
    condition     = alltrue([for secret in aws_ssm_parameter.webhook_secret : secret.value_wo_version == 1])
    error_message = "The secret has to go through the write-only argument, which keeps it out of the state."
  }
}

run "nobody_gets_alerts_without_an_address" {
  command = apply

  assert {
    condition     = length(aws_sns_topic_subscription.alerts) == 0
    error_message = "The address is optional."
  }
}

run "alerts_go_to_the_address" {
  command = apply

  variables {
    alert_email = "alerts@example.com"
  }

  assert {
    condition     = alltrue([for subscription in aws_sns_topic_subscription.alerts : subscription.protocol == "email"]) && length(aws_sns_topic_subscription.alerts) == 2
    error_message = "Both topics have to reach the address."
  }
}

run "a_preview_can_only_delete_preview_state" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy : environment => flatten([
        for statement in policy.statement : tolist(statement.resources) if statement.sid == "UnlockState"
      ])
      } == {
      preview    = ["arn:aws:s3:::evergreen-terraform-state-123456789012-us-east-1-an/preview/*"]
      staging    = ["arn:aws:s3:::evergreen-terraform-state-123456789012-us-east-1-an/staging/*.tflock"]
      production = ["arn:aws:s3:::evergreen-terraform-state-123456789012-us-east-1-an/production/*.tflock"]
    }
    error_message = "Staging and production state can't be deletable by the pipeline."
  }
}

run "a_role_can_not_change_the_api_of_another_environment" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy : environment => flatten([
        for statement in policy.statement : [
          for condition in statement.condition :
          "${statement.effect} ${one(statement.actions)} ${condition.test} ${condition.variable} ${one(condition.values)}"
          if condition.test == "StringNotLike"
        ] if statement.sid == "LeaveOtherEnvironmentsAlone"
      ])
      } == {
      preview    = ["Deny apigateway:* StringNotLike aws:ResourceTag/Environment pr-*"]
      staging    = ["Deny apigateway:* StringNotLike aws:ResourceTag/Environment staging"]
      production = ["Deny apigateway:* StringNotLike aws:ResourceTag/Environment production"]
    }
    error_message = "Every deploy role has to be kept away from the APIs of other environments."
  }
}

run "policies_are_known_before_they_are_applied" {
  command = plan

  assert {
    condition = alltrue([
      for policy in concat(values(aws_iam_role_policy.deploy), values(aws_iam_policy.environment_boundary), [aws_iam_role_policy.drift]) : policy.policy != ""
    ])
    error_message = "A plan has to show every policy in full, so their ARNs can't come from new resources."
  }
}

run "a_second_provider_is_not_created" {
  command = apply

  variables {
    create_github_provider = false
  }

  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 0
    error_message = "An account can only have one GitHub provider."
  }
}
