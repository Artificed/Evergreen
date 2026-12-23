mock_provider "aws" {
  mock_resource "aws_cognito_user_pool" {
    defaults = {
      id       = "us-east-1_mock"
      endpoint = "cognito-idp.us-east-1.amazonaws.com/us-east-1_mock"
    }
  }
}

variables {
  name      = "evergreen-test-users"
  protected = true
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

run "tokens_end_soon" {
  command = apply

  assert {
    condition = [
      "${aws_cognito_user_pool_client.api.access_token_validity} ${aws_cognito_user_pool_client.api.token_validity_units[0].access_token}",
      "${aws_cognito_user_pool_client.api.id_token_validity} ${aws_cognito_user_pool_client.api.token_validity_units[0].id_token}",
      "${aws_cognito_user_pool_client.api.refresh_token_validity} ${aws_cognito_user_pool_client.api.token_validity_units[0].refresh_token}",
    ] == ["60 minutes", "60 minutes", "24 hours"]
    error_message = "A token of the page lasts an hour, and a session as long as a demo account."
  }

  assert {
    condition     = aws_cognito_user_pool_client.api.refresh_token_rotation[0].feature == "ENABLED" && aws_cognito_user_pool_client.api.enable_token_revocation
    error_message = "A refresh token can only be used once."
  }
}

run "there_are_two_roles" {
  command = apply

  assert {
    condition     = toset([for role in aws_cognito_user_group.role : role.name]) == toset(["guest", "operator"])
    error_message = "The code checks these two names."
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

run "the_issuer_is_the_address_in_the_tokens" {
  command = apply

  assert {
    condition     = output.issuer == "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_mock"
    error_message = "API Gateway compares this address with the one in the token."
  }
}
