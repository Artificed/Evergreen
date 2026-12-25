mock_provider "aws" {
  mock_resource "aws_cognito_user_pool" {
    defaults = {
      id = "us-east-1_mock"
    }
  }
}

mock_provider "random" {
  mock_resource "random_id" {
    defaults = {
      hex = "0a1b2c3d"
    }
  }
}

variables {
  name          = "evergreen-test-users"
  protected     = true
  operator_page = "https://evergreen.example.com/operator"
}

run "only_the_api_can_sign_users_in" {
  command = apply

  assert {
    condition = alltrue([
      for client in [aws_cognito_user_pool_client.api, aws_cognito_user_pool_client.operator] :
      client.explicit_auth_flows == toset(["ALLOW_ADMIN_USER_PASSWORD_AUTH"])
    ])
    error_message = "Both clients can only allow the sign-in that needs AWS credentials. Without a list, Cognito allows more."
  }
}

run "users_can_only_change_their_locale" {
  command = apply

  assert {
    condition = alltrue([
      for client in [aws_cognito_user_pool_client.api, aws_cognito_user_pool_client.operator] :
      client.write_attributes == toset(["locale"])
    ])
    error_message = "Users can't change any other attribute, like their email address. An empty list would allow all of them."
  }
}

run "the_domain_has_no_reserved_word" {
  command = apply

  assert {
    condition     = !can(regex("aws|amazon|cognito", aws_cognito_user_pool_domain.this.domain))
    error_message = "Cognito refuses domains with the words aws, amazon and cognito."
  }
}
