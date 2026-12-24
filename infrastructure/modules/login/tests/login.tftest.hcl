mock_provider "aws" {
  mock_resource "aws_cognito_user_pool" {
    defaults = {
      id       = "us-east-1_mock"
      endpoint = "cognito-idp.us-east-1.amazonaws.com/us-east-1_mock"
    }
  }

  mock_resource "aws_cognito_resource_server" {
    defaults = {
      scope_identifiers = ["evergreen/operate"]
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

run "users_cannot_sign_up_or_reset_a_password" {
  command = apply

  assert {
    condition     = aws_cognito_user_pool.this.admin_create_user_config[0].allow_admin_create_user_only
    error_message = "Only the API can create users."
  }

  assert {
    condition     = one(aws_cognito_user_pool.this.account_recovery_setting[0].recovery_mechanism[*].name) == "admin_only"
    error_message = "Only an admin can reset a password."
  }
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

  assert {
    condition     = aws_cognito_user_pool_client.api.prevent_user_existence_errors == "ENABLED"
    error_message = "An error can't tell whether a user exists."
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

run "operators_log_in_with_the_code_flow" {
  command = apply

  assert {
    condition     = aws_cognito_user_pool_client.operator.allowed_oauth_flows == toset(["code"]) && aws_cognito_user_pool_client.operator.supported_identity_providers == toset(["COGNITO"])
    error_message = "Operators can only use the code flow, which keeps tokens out of the URL."
  }

  assert {
    condition     = aws_cognito_user_pool_client.operator.callback_urls == toset(["https://evergreen.example.com/operator"])
    error_message = "The login can only return to the page for operators."
  }
}

run "the_domain_has_no_reserved_word" {
  command = apply

  assert {
    condition     = !can(regex("aws|amazon|cognito", aws_cognito_user_pool_domain.this.domain))
    error_message = "Cognito refuses domains with the words aws, amazon and cognito."
  }
}

run "operators_can_use_mfa" {
  command = apply

  assert {
    condition     = aws_cognito_user_pool.this.mfa_configuration == "OPTIONAL" && aws_cognito_user_pool.this.software_token_mfa_configuration[0].enabled
    error_message = "MFA has to be optional, because operators need it and guests can't use it."
  }
}

run "operators_only_get_their_own_scope" {
  command = apply

  assert {
    condition     = aws_cognito_user_pool_client.operator.allowed_oauth_scopes == toset(["openid", "evergreen/operate"])
    error_message = "The client can only have the scopes openid and evergreen/operate."
  }
}

run "refresh_tokens_work_only_once" {
  command = apply

  assert {
    condition = alltrue([
      for client in [aws_cognito_user_pool_client.api, aws_cognito_user_pool_client.operator] :
      client.refresh_token_rotation[0].feature == "ENABLED" && client.enable_token_revocation
    ])
    error_message = "Both clients need refresh token rotation and revocation."
  }
}

run "the_user_pool_is_protected" {
  command = apply

  assert {
    condition     = aws_cognito_user_pool.this.deletion_protection == "ACTIVE"
    error_message = "The user pool needs deletion protection."
  }
}

run "the_user_pool_of_a_preview_can_be_deleted" {
  command = apply

  variables {
    protected = false
  }

  assert {
    condition     = aws_cognito_user_pool.this.deletion_protection == "INACTIVE"
    error_message = "The user pool of a preview can't have deletion protection."
  }
}
