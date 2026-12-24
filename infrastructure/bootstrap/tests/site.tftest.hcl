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

  mock_resource "aws_iam_policy" {
    defaults = {
      arn = "arn:aws:iam::123456789012:policy/mock"
    }
  }
}

variables {
  account_id        = "123456789012"
  environments      = ["preview", "staging", "production"]
  github_repository = "owner@7/evergreen@42"
  budget_email      = "owner@example.com"
}

run "every_environment_only_reaches_its_own_site" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy_site : environment => [
        for statement in policy.statement : statement.sid
        if !alltrue([
          for resource in statement.resources : strcontains(resource, trimsuffix(local.name_patterns[environment], "*"))
          ]) && !anytrue([
          for condition in statement.condition : condition.values == tolist([local.environment_tags[environment]])
        ])
      ]
      } == {
      for environment in var.environments : environment => [
        "CreatingOriginAccessControlsOnlyAcceptsAllResources",
        "OriginAccessControlsCanOnlyBeDeletedWhenNobodyUsesThem",
      ]
    }
    error_message = "Every other statement has to name the environment in its resources or in a condition."
  }

  assert {
    condition = !anytrue(flatten([
      for policy in data.aws_iam_policy_document.deploy_site : [
        for statement in policy.statement : contains(statement.actions, "cloudfront:UpdateOriginAccessControl")
      ]
    ]))
    error_message = "No deploy role can change an origin access control, because it has no tag that says whose it is."
  }

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy_site : environment => flatten([
        for statement in policy.statement : [
          for condition in statement.condition : "${condition.test} ${condition.variable} ${one(condition.values)}"
        ] if contains(statement.actions, "cloudfront:GetDistribution")
      ])
      } == {
      preview    = ["StringLikeIfExists aws:ResourceTag/Environment pr-*"]
      staging    = ["StringLikeIfExists aws:ResourceTag/Environment staging"]
      production = ["StringLikeIfExists aws:ResourceTag/Environment production"]
    }
    error_message = "Reading a distribution has to check its tag, because its settings have the origin secret."
  }
}

run "only_previews_can_delete_a_site" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy_site : environment => join(" ", sort(flatten([
        for statement in policy.statement : [
          for action in statement.actions : action if can(regex(":Delete(Bucket|Distribution|Object|ObjectVersion)$", action))
        ]
      ])))
      } == {
      preview    = "cloudfront:DeleteDistribution s3:DeleteBucket s3:DeleteObject s3:DeleteObjectVersion"
      staging    = ""
      production = ""
    }
    error_message = "The deploy roles of staging and production can't delete a site."
  }
}

run "the_pipeline_cannot_start_a_paid_plan" {
  command = apply

  assert {
    condition = alltrue([
      for policy in data.aws_iam_policy_document.deploy_firewall : toset(flatten([
        for statement in policy.statement : tolist(statement.actions) if contains(statement.resources, "*")
        ])) == toset([
        "cloudwatch:GetMetricData",
        "pricingplanmanager:CancelSubscription",
        "pricingplanmanager:CreateSubscription",
        "pricingplanmanager:GetSubscription",
        "shield:ListProtections",
      ])
    ])
    error_message = "The deploy roles can't approve a paid plan or change to one."
  }

  assert {
    condition     = keys(aws_iam_role_policy_attachment.deploy_firewall) == ["production", "staging"]
    error_message = "Previews can't have the policy for the firewall."
  }

  assert {
    condition = !anytrue(flatten([
      for policy in concat(values(data.aws_iam_policy_document.deploy_site), values(data.aws_iam_policy_document.deploy)) : [
        for statement in policy.statement : [
          for action in statement.actions : can(regex("^(pricingplanmanager|wafv2):", action))
        ]
      ]
    ]))
    error_message = "Only the policy for the firewall can allow anything about WAF and pricing plans."
  }
}

run "deploy_roles_only_reach_page_buckets" {
  command = apply

  assert {
    condition = local.page_buckets == {
      preview    = "arn:aws:s3:::evergreen-pr-*page-123456789012-us-east-1-an"
      staging    = "arn:aws:s3:::evergreen-staging-*page-123456789012-us-east-1-an"
      production = "arn:aws:s3:::evergreen-production-*page-123456789012-us-east-1-an"
    }
    error_message = "The pattern can only match the page buckets of the environment."
  }
}

run "the_drift_check_can_only_read_the_sites" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for statement in data.aws_iam_policy_document.drift_site.statement : [
        for action in statement.actions : can(regex(":(Describe|Get|List)", action))
      ]
    ]))
    error_message = "The drift check can only read."
  }
}
