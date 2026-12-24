mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{}"
    }
  }

  mock_resource "aws_iam_policy" {
    defaults = {
      arn = "arn:aws:iam::123456789012:policy/mock"
    }
  }

  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/mock"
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
  environments      = ["preview", "staging"]
  github_repository = "owner@7/evergreen@42"
  budget_email      = "owner@example.com"
}

run "a_fault_can_only_hit_the_copy_that_drills_run_on" {
  command = apply

  assert {
    condition = {
      for name, template in aws_fis_experiment_template.faults : name => sort(flatten([
        for target in template.target : tolist(target.resource_arns)
      ]))
      } == {
      functions-crash = tolist([
        "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-0-processor",
        "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-0-webhook",
      ])
      stripe-is-down = tolist(["arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-0-stripe"])
      stripe-is-slow = tolist(["arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-0-stripe"])
    }
    error_message = "Staging and production can't be broken by a drill."
  }

  assert {
    condition = toset(flatten([
      for statement in data.aws_iam_policy_document.faults.statement : tolist(statement.resources)
      ])) == toset([
      "*",
      "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-0-processor",
      "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-0-stripe",
      "arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-0-webhook",
      "arn:aws:s3:::evergreen-faults-123456789012-us-east-1-an/evergreen-pr-0/*",
    ])
    error_message = "The role behind the faults only knows the functions of the drill."
  }
}

run "a_fault_ends_by_itself_after_a_few_minutes" {
  command = apply

  assert {
    condition     = alltrue([for fault in local.faults : fault.minutes * length(fault.functions) <= 4])
    error_message = "AWS charges $0.10 for every minute and function."
  }

  assert {
    condition     = alltrue([for template in aws_fis_experiment_template.faults : length(template.experiment_report_configuration) == 0])
    error_message = "A report of AWS costs $5."
  }
}

run "the_drill_can_only_touch_its_own_copy" {
  command = apply

  assert {
    condition = {
      for statement in data.aws_iam_policy_document.drill[0].statement : statement.sid => sort(statement.resources)
      if anytrue([for action in statement.actions : can(regex("^(dynamodb|sqs|ssm):", action))])
      } == {
      SaveAndCheckTheCustomersOfTheDrill = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-0-app"])
      SeeWhatStillWaits                  = tolist(["arn:aws:sqs:us-east-1:123456789012:evergreen-pr-0-events*"])
      SignWebhooks                       = tolist(["arn:aws:ssm:us-east-1:123456789012:parameter/evergreen/preview/stripe/webhook-secret"])
    }
    error_message = "The drill can't read the customers, the queues or the secrets of another environment."
  }

  assert {
    condition = [
      for statement in data.aws_iam_policy_document.drill[0].statement : one(statement.actions) if contains(statement.resources, "*")
    ] == ["fis:ListExperimentTemplates"]
    error_message = "The drill can only use all resources where AWS accepts nothing else."
  }
}

run "only_a_preview_can_have_a_stand_in_for_stripe" {
  command = apply

  assert {
    condition = {
      for environment, policy in data.aws_iam_policy_document.deploy : environment => flatten([
        for statement in policy.statement : tolist(statement.resources) if contains(statement.actions, "lambda:CreateFunctionUrlConfig")
      ])
      } == {
      preview = ["arn:aws:lambda:us-east-1:123456789012:function:evergreen-pr-0-stripe:live"]
      staging = []
    }
    error_message = "Only the stand-in of a drill can get an address of its own."
  }
}

run "an_account_without_previews_has_no_drills" {
  command   = apply
  state_key = "without_previews"

  variables {
    environments = ["production"]
  }

  assert {
    condition     = length(aws_fis_experiment_template.faults) + length(aws_iam_role.drill) + length(aws_iam_role.faults) + length(aws_s3_bucket.faults) == 0
    error_message = "Nothing in the account of production can be broken on purpose."
  }
}
