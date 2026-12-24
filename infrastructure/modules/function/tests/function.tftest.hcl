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
  boundary              = "evergreen-boundary-test"
  package               = "./tests/function.tftest.hcl"
  release               = "abc123"
  handler               = "evergreen.api.handler.handler"
  layers                = []
  memory_mb             = 1024
  timeout_seconds       = 15
  environment_variables = { TABLE_NAME = "table" }
  log_retention_days    = 3
}

run "role_stays_inside_the_boundary" {
  command = apply

  assert {
    condition     = aws_iam_role.this.permissions_boundary == "arn:aws:iam::123456789012:policy/evergreen-boundary-test"
    error_message = "Every function role needs the permissions boundary."
  }
}

run "permissions_are_known_before_they_are_applied" {
  command = plan

  assert {
    condition     = aws_iam_role_policy.this.policy != ""
    error_message = "A plan has to show the policy in full, so its ARNs can't come from new resources."
  }
}

run "the_name_and_the_arn_match" {
  command = apply

  assert {
    condition     = output.arn == "arn:aws:lambda:us-east-1:123456789012:function:${aws_lambda_alias.live.function_name}:${aws_lambda_alias.live.name}"
    error_message = "The ARN in the policies has to be the ARN of the alias."
  }
}
