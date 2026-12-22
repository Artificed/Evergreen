mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{}"
    }
  }

  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/mock"
    }
  }
}

variables {
  account_id            = "123456789012"
  name                  = "evergreen-test-api"
  package               = "./tests/function.tftest.hcl"
  handler               = "evergreen.api.handler.handler"
  layers                = []
  memory_mb             = 1024
  timeout_seconds       = 15
  environment_variables = {}
  log_retention_days    = 3
}

run "role_stays_inside_the_boundary" {
  command = apply

  assert {
    condition     = aws_iam_role.this.permissions_boundary == "arn:aws:iam::123456789012:policy/evergreen-boundary"
    error_message = "Every function role needs the permissions boundary."
  }
}

run "logs_go_to_the_managed_log_group" {
  command = apply

  assert {
    condition     = aws_lambda_function.this.logging_config[0].log_group == aws_cloudwatch_log_group.this.name
    error_message = "The function has to write to the log group that has a retention."
  }
}

run "permissions_are_known_before_they_are_applied" {
  command = plan

  assert {
    condition     = aws_iam_role_policy.this.policy != ""
    error_message = "A plan has to show the policy in full, so its ARNs can't come from new resources."
  }
}
