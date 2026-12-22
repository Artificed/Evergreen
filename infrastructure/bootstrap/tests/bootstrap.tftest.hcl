mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{}"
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
        if length(setintersection(statement.actions, ["iam:CreateRole", "iam:PutRolePolicy", "iam:AttachRolePolicy"])) > 0
      ]
    ]))
    error_message = "Creating a role or its policy has to require the permissions boundary."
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
    condition     = alltrue([for policy in aws_iam_role_policy.deploy : policy.policy != ""]) && aws_iam_role_policy.drift.policy != ""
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
