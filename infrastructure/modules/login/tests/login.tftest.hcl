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
    condition     = aws_cognito_user_pool_client.operator.logout_urls == toset(["https://evergreen.example.com/operator"])
    error_message = "Without it, Cognito refuses to log an operator out."
  }

  assert {
    condition     = aws_cognito_user_pool_client.operator.explicit_auth_flows == toset(["ALLOW_ADMIN_USER_PASSWORD_AUTH"])
    error_message = "Without a list, Cognito lets anyone who knows the ID of the client sign in without the login page."
  }

  assert {
    condition     = aws_cognito_user_pool_domain.this.managed_login_version == 2 && aws_cognito_managed_login_branding.operator.client_id == aws_cognito_user_pool_client.operator.id
    error_message = "The login page only works with a style for the client."
  }
}

run "the_login_page_looks_like_the_site" {
  command = apply

  assert {
    condition     = toset([for asset in aws_cognito_managed_login_branding.operator.asset : asset.category]) == toset(["FAVICON_SVG", "FORM_LOGO"])
    error_message = "An operator has to see whose login page this is before typing a password."
  }

  assert {
    condition     = !jsondecode(aws_cognito_managed_login_branding.operator.settings).components.pageBackground.image.enabled
    error_message = "The site has no colorful shapes in the background."
  }
}

run "the_login_page_has_an_address_that_nobody_else_has" {
  command = apply

  assert {
    condition     = output.url == "https://evergreen-test-users-0a1b2c3d.auth.us-east-1.amazoncognito.com"
    error_message = "All customers of AWS share these addresses."
  }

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
    condition     = output.client_ids == { guest = aws_cognito_user_pool_client.api.id, operator = aws_cognito_user_pool_client.operator.id }
    error_message = "API Gateway only accepts tokens that were made for these clients."
  }

  assert {
    condition     = output.scopes == { guest = "aws.cognito.signin.user.admin", operator = "evergreen/operate" }
    error_message = "API Gateway tells the roles apart by their scope."
  }

  assert {
    condition     = aws_cognito_user_pool_client.operator.allowed_oauth_scopes == toset(["openid", "evergreen/operate"])
    error_message = "Cognito leaves the role out of a token without openid, and with any other scope the token could also change the user."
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
    condition = [
      "${aws_cognito_user_pool_client.operator.access_token_validity} ${aws_cognito_user_pool_client.operator.token_validity_units[0].access_token}",
      "${aws_cognito_user_pool_client.operator.refresh_token_validity} ${aws_cognito_user_pool_client.operator.token_validity_units[0].refresh_token}",
    ] == ["15 minutes", "8 hours"]
    error_message = "An operator logs in once per working day."
  }

  assert {
    condition = alltrue([
      for client in [aws_cognito_user_pool_client.api, aws_cognito_user_pool_client.operator] :
      client.refresh_token_rotation[0].feature == "ENABLED" && client.enable_token_revocation
    ])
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
