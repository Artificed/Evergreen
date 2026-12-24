mock_provider "aws" {
  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:us-east-1:123456789012:log-group:mock"
    }
  }

  mock_resource "aws_apigatewayv2_api" {
    defaults = {
      execution_arn = "arn:aws:execute-api:us-east-1:123456789012:mock"
    }
  }

  mock_resource "aws_apigatewayv2_authorizer" {
    defaults = {
      id = "mock"
    }
  }

  mock_resource "aws_apigatewayv2_stage" {
    defaults = {
      tags_all = { Environment = "test" }
    }
  }
}

mock_provider "aws" {
  alias = "untagged"
}

variables {
  name               = "evergreen-test-http"
  log_retention_days = 3

  login = {
    issuer     = "https://login.example.com/pool"
    client_ids = { guest = "client-for-guests", operator = "client-for-operators" }
    scopes     = { guest = "scope-of-guests", operator = "scope-of-operators" }
  }

  functions = {
    api = {
      name       = "evergreen-test-api"
      alias      = "live"
      invoke_arn = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/api:live/invocations"
      routes = {
        "GET /v1/version"         = { roles = [], requests_per_second = 20, burst = 40 }
        "POST /v1/demo/session"   = { roles = [], requests_per_second = 2, burst = 5 }
        "POST /v1/portal"         = { roles = ["guest"], requests_per_second = 20, burst = 40 }
        "GET /v1/admin/customers" = { roles = ["guest", "operator"], requests_per_second = 20, burst = 40 }
        "POST /v1/admin/redrive"  = { roles = ["operator"], requests_per_second = 20, burst = 40 }
      }
    }
    webhook = {
      name       = "evergreen-test-webhook"
      alias      = "live"
      invoke_arn = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/webhook:live/invocations"
      routes = {
        "POST /webhooks/stripe" = { roles = [], requests_per_second = 50, burst = 100 }
      }
    }
  }
}

run "every_route_has_a_limit" {
  command = apply

  assert {
    condition     = toset(aws_apigatewayv2_stage.default.route_settings[*].route_key) == toset(keys(aws_apigatewayv2_route.function))
    error_message = "Every route needs its own limits."
  }
}

run "every_route_only_accepts_the_tokens_of_its_roles" {
  command = apply

  assert {
    condition = {
      for key, route in aws_apigatewayv2_route.function : key => route.authorization_type
      } == {
      "GET /v1/version"         = "NONE"
      "POST /v1/demo/session"   = "NONE"
      "POST /v1/portal"         = "JWT"
      "GET /v1/admin/customers" = "JWT"
      "POST /v1/admin/redrive"  = "JWT"
      "POST /webhooks/stripe"   = "NONE"
    }
    error_message = "Every route with a role has to check the token."
  }

  assert {
    condition = {
      for key, route in aws_apigatewayv2_route.function : key => sort(route.authorization_scopes)
      if route.authorizer_id == "mock"
      } == {
      "POST /v1/portal"         = tolist(["scope-of-guests"])
      "GET /v1/admin/customers" = tolist(["scope-of-guests", "scope-of-operators"])
      "POST /v1/admin/redrive"  = tolist(["scope-of-operators"])
    }
    error_message = "Every route has to accept the scopes of its roles and no others."
  }

  assert {
    condition = [
      for settings in aws_apigatewayv2_authorizer.access_token.jwt_configuration : [settings.issuer, tolist(settings.audience)]
    ] == [["https://login.example.com/pool", tolist(["client-for-guests", "client-for-operators"])]]
    error_message = "The API can only accept tokens that the user pool made for its own clients."
  }
}

run "the_api_can_call_the_alias" {
  command = apply

  assert {
    condition     = { for key, permission in aws_lambda_permission.live : key => permission.qualifier } == { api = "live", webhook = "live" }
    error_message = "API Gateway needs the permission to call the alias."
  }
}

run "the_stage_has_no_tags" {
  command = apply

  assert {
    condition     = length(aws_apigatewayv2_stage.default.tags_all) == 0
    error_message = "The permission to create a stage with tags would also let a preview add one to staging's API."
  }
}

run "access_logs_hold_no_personal_data" {
  command = apply

  assert {
    condition = alltrue([
      for field in ["sourceIp", "userAgent", "authorizer", "path"] :
      !strcontains(aws_apigatewayv2_stage.default.access_log_settings[0].format, field)
    ])
    error_message = "The access log can't have personal data."
  }
}

run "the_access_log_has_the_latency_as_a_number" {
  command = apply

  assert {
    condition = jsondecode(replace(
      aws_apigatewayv2_stage.default.access_log_settings[0].format, "$context.responseLatency", "123"
    )).latency == 123
    error_message = "The latency has to be a number, because a metric filter can't compare text."
  }
}
