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

run "nobody_can_sign_up_or_reset_a_password_alone" {
  command = apply

  assert {
    condition     = aws_cognito_user_pool.this.admin_create_user_config[0].allow_admin_create_user_only
    error_message = "Only the API can make users."
  }

  assert {
    condition     = one(aws_cognito_user_pool.this.account_recovery_setting[0].recovery_mechanism[*].name) == "admin_only"
    error_message = "Cognito would send an email for any other way to get back in."
  }
}

run "only_the_api_can_sign_users_in" {
  command = apply

  assert {
    condition     = aws_cognito_user_pool_client.api.explicit_auth_flows == toset(["ALLOW_ADMIN_USER_PASSWORD_AUTH"])
    error_message = "Every other way to sign in works for anyone who knows the ID of the client."
  }

  assert {
    condition     = aws_cognito_user_pool_client.api.prevent_user_existence_errors == "ENABLED"
    error_message = "An error can't tell whether a user exists."
  }
}

run "nobody_can_make_cognito_send_an_email" {
  command = apply

  assert {
    condition = alltrue([
      for client in [aws_cognito_user_pool_client.api, aws_cognito_user_pool_client.operator] :
      client.write_attributes == toset(["locale"])
    ])
    error_message = "Whoever can add an email address to their user can send a code to it. An empty list allows every attribute."
  }
}

run "operators_log_in_on_the_page_of_cognito" {
  command = apply

  assert {
    condition     = aws_cognito_user_pool_client.operator.allowed_oauth_flows == toset(["code"]) && aws_cognito_user_pool_client.operator.supported_identity_providers == toset(["COGNITO"])
    error_message = "Every other flow puts a token into the address of the page."
  }

  assert {
    condition     = aws_cognito_user_pool_client.operator.callback_urls == toset(["https://evergreen.example.com/operator"])
    error_message = "The login page can't send a code to anywhere else."
  }

  assert {
    condition     = aws_cognito_user_pool_client.operator.explicit_auth_flows == toset(["ALLOW_ADMIN_USER_PASSWORD_AUTH"])
    error_message = "Without a list, Cognito lets anyone who knows the ID of the client sign in without the login page."
  }
}

run "the_login_page_has_an_address_that_nobody_else_has" {
  command = apply

  assert {
    condition     = !can(regex("aws|amazon|cognito", aws_cognito_user_pool_domain.this.domain))
    error_message = "Cognito refuses these words."
  }
}

run "a_code_from_an_authenticator_app_can_be_the_second_factor" {
  command = apply

  assert {
    condition     = aws_cognito_user_pool.this.mfa_configuration == "OPTIONAL" && aws_cognito_user_pool.this.software_token_mfa_configuration[0].enabled
    error_message = "Operators need a second factor, and guests can't have one."
  }
}

run "each_role_has_its_own_client_and_scope" {
  command = apply

  assert {
    condition     = aws_cognito_user_pool_client.operator.allowed_oauth_scopes == toset(["openid", "evergreen/operate"])
    error_message = "Cognito leaves the role out of a token without openid, and with any other scope the token could also change the user."
  }
}

run "tokens_end_soon" {
  command = apply

  assert {
    condition = alltrue([
      for client in [aws_cognito_user_pool_client.api, aws_cognito_user_pool_client.operator] :
      client.refresh_token_rotation[0].feature == "ENABLED" && client.enable_token_revocation
    ])
    error_message = "A refresh token can only be used once."
  }
}

run "users_are_protected" {
  command = apply

  assert {
    condition     = aws_cognito_user_pool.this.deletion_protection == "ACTIVE"
    error_message = "A protected user pool can't be deleted."
  }
}

run "a_preview_can_be_removed" {
  command = apply

  variables {
    protected = false
  }

  assert {
    condition     = aws_cognito_user_pool.this.deletion_protection == "INACTIVE"
    error_message = "A preview has to be able to remove its user pool."
  }
}
