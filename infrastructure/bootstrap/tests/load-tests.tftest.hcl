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

run "faults_only_reach_the_load_test" {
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
    error_message = "The faults can only target the functions of the load test."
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
    error_message = "The role for the faults can only reach the functions of the load test."
  }
}

run "experiments_stay_cheap" {
  command = apply

  assert {
    condition     = alltrue([for fault in local.faults : fault.minutes * length(fault.functions) <= 4])
    error_message = "An experiment can take at most 4 minutes, added up over its functions."
  }

  assert {
    condition     = alltrue([for template in aws_fis_experiment_template.faults : length(template.experiment_report_configuration) == 0])
    error_message = "An experiment can't have a report, because each one costs $5."
  }
}

run "the_load_test_only_reaches_its_own_copy" {
  command = apply

  assert {
    condition = {
      for statement in data.aws_iam_policy_document.load_test[0].statement : statement.sid => sort(statement.resources)
      if anytrue([for action in statement.actions : can(regex("^(dynamodb|sqs|ssm):", action))])
      } == {
      UseTable             = tolist(["arn:aws:dynamodb:us-east-1:123456789012:table/evergreen-pr-0-app"])
      ReadQueues           = tolist(["arn:aws:sqs:us-east-1:123456789012:evergreen-pr-0-events*"])
      ReadTheSigningSecret = tolist(["arn:aws:ssm:us-east-1:123456789012:parameter/evergreen/preview/stripe/webhook-secret"])
    }
    error_message = "The load test can only use its own table and queues and the signing secret of previews."
  }

  assert {
    condition = [
      for statement in data.aws_iam_policy_document.load_test[0].statement : one(statement.actions) if contains(statement.resources, "*")
    ] == ["fis:ListExperimentTemplates"]
    error_message = "The load test can only use all resources to list the experiments."
  }
}

run "only_a_load_test_can_have_a_function_url" {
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
    error_message = "Only the fake Stripe of a load test can have a function URL."
  }
}

run "an_account_without_previews_has_no_load_tests" {
  command   = apply
  state_key = "without_previews"

  variables {
    environments = ["production"]
  }

  assert {
    condition     = length(aws_fis_experiment_template.faults) + length(aws_iam_role.load_test) + length(aws_iam_role.faults) + length(aws_s3_bucket.faults) == 0
    error_message = "The production account can't have faults or a role for load tests."
  }
}
