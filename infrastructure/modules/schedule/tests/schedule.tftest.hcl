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
  account_id    = "123456789012"
  name          = "evergreen-test-cleanup"
  boundary      = "evergreen-boundary-test"
  function_name = "evergreen-test-cleanup"
  expression    = "cron(17 3 * * ? *)"
}

run "the_schedule_starts_the_function" {
  command = apply

  assert {
    condition     = aws_scheduler_schedule.this.target[0].arn == "arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-cleanup"
    error_message = "The schedule has to start the function it was made for."
  }

  assert {
    condition     = aws_scheduler_schedule.this.schedule_expression == "cron(17 3 * * ? *)" && aws_scheduler_schedule.this.schedule_expression_timezone == "UTC"
    error_message = "The time has to be the one that was asked for, in UTC."
  }
}

run "the_role_can_only_start_that_function" {
  command = apply

  assert {
    condition = [
      for statement in data.aws_iam_policy_document.permissions.statement : [statement.actions, statement.resources]
    ] == [[toset(["lambda:InvokeFunction"]), toset(["arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-cleanup"])]]
    error_message = "The schedule needs nothing else."
  }

  assert {
    condition     = aws_iam_role.this.permissions_boundary == "arn:aws:iam::123456789012:policy/evergreen-boundary-test"
    error_message = "Every role needs the permissions boundary."
  }
}

run "only_this_schedule_can_use_the_role" {
  command = apply

  assert {
    condition = toset([
      for condition in data.aws_iam_policy_document.trust.statement[0].condition :
      "${condition.test} ${condition.variable} ${one(condition.values)}"
      ]) == toset([
      "StringEquals aws:SourceAccount 123456789012",
      "ArnEquals aws:SourceArn arn:aws:scheduler:us-east-1:123456789012:schedule-group/evergreen-test-cleanup",
    ])
    error_message = "A schedule of another group or account can't borrow the role."
  }
}

run "permissions_are_known_before_they_are_applied" {
  command = plan

  assert {
    condition     = aws_iam_role_policy.this.policy != ""
    error_message = "A plan has to show the policy in full, so its ARNs can't come from new resources."
  }
}
