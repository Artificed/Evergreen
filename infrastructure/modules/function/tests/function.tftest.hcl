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

run "extra_permissions_are_added_to_the_logs_and_traces" {
  command = apply

  variables {
    permissions = jsonencode({ Version = "2012-10-17", Statement = [] })
  }

  assert {
    condition     = data.aws_iam_policy_document.permissions.source_policy_documents == tolist([var.permissions])
    error_message = "The role has to get the permissions that the function asked for."
  }

  assert {
    condition     = length(data.aws_iam_policy_document.permissions.statement) == 2
    error_message = "Every function still has to write its logs and traces."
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

run "the_name_and_the_arn_match" {
  command = apply

  assert {
    condition     = output.arn == "arn:aws:lambda:us-east-1:123456789012:function:${aws_lambda_alias.live.function_name}:${aws_lambda_alias.live.name}"
    error_message = "The ARN in the policies has to be the ARN of the alias."
  }
}

run "the_arn_is_known_before_it_exists" {
  command = plan

  assert {
    condition     = output.arn == "arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-api:live"
    error_message = "A plan has to show every policy in full."
  }
}

run "every_release_is_a_version_of_its_own" {
  command = apply

  assert {
    condition     = aws_lambda_function.this.publish
    error_message = "Without a version, there's nothing to go back to."
  }

  assert {
    condition     = one(aws_lambda_function.this.environment).variables == tomap({ RELEASE = "abc123", TABLE_NAME = "table" })
    error_message = "The release makes every version different, and the logs show which one wrote a line."
  }

  assert {
    condition     = output.version == aws_lambda_function.this.version && output.invoke_arn == aws_lambda_alias.live.invoke_arn
    error_message = "The pipeline needs the new version, and API Gateway the alias."
  }
}

run "the_first_version_gets_the_traffic" {
  command = apply

  assert {
    condition     = aws_lambda_alias.live.function_version == aws_lambda_function.this.version
    error_message = "A new function has to work right away."
  }
}
