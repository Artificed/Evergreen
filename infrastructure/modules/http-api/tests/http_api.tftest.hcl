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
}

mock_provider "aws" {
  alias = "untagged"
}

variables {
  name               = "evergreen-test-http"
  log_retention_days = 3

  login = {
    issuer    = "https://login.example.com/pool"
    client_id = "client"
    scope     = "scope-of-access-tokens"
  }

  functions = {
    api = {
      name       = "evergreen-test-api"
      invoke_arn = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/api/invocations"
      routes = {
        "GET /v1/hello"         = { public = true, requests_per_second = 20, burst = 40 }
        "POST /v1/demo/session" = { public = true, requests_per_second = 2, burst = 5 }
        "POST /v1/portal"       = { public = false, requests_per_second = 20, burst = 40 }
      }
    }
    webhook = {
      name       = "evergreen-test-webhook"
      invoke_arn = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/webhook/invocations"
      routes = {
        "POST /webhooks/stripe" = { public = true, requests_per_second = 50, burst = 100 }
      }
    }
  }
}

run "only_listed_routes_exist_and_each_has_a_limit" {
  command = apply

  assert {
    condition     = toset(keys(aws_apigatewayv2_route.function)) == toset(["GET /v1/hello", "POST /v1/demo/session", "POST /v1/portal", "POST /webhooks/stripe"])
    error_message = "The API has to expose exactly the listed routes."
  }

  assert {
    condition = {
      for settings in aws_apigatewayv2_stage.default.route_settings :
      settings.route_key => [settings.throttling_rate_limit, settings.throttling_burst_limit]
      } == {
      "GET /v1/hello"         = [20, 40]
      "POST /v1/demo/session" = [2, 5]
      "POST /v1/portal"       = [20, 40]
      "POST /webhooks/stripe" = [50, 100]
    }
    error_message = "Every route needs its own limits."
  }
}

run "only_public_routes_work_without_an_access_token" {
  command = apply

  assert {
    condition = {
      for key, route in aws_apigatewayv2_route.function : key => route.authorization_type
      } == {
      "GET /v1/hello"         = "NONE"
      "POST /v1/demo/session" = "NONE"
      "POST /v1/portal"       = "JWT"
      "POST /webhooks/stripe" = "NONE"
    }
    error_message = "A route that isn't marked as public has to check the token."
  }

  assert {
    condition     = aws_apigatewayv2_route.function["POST /v1/portal"].authorizer_id == "mock" && aws_apigatewayv2_route.function["POST /v1/portal"].authorization_scopes == toset(["scope-of-access-tokens"])
    error_message = "Without the scope, API Gateway would also accept an ID token."
  }

  assert {
    condition = [
      for settings in aws_apigatewayv2_authorizer.access_token.jwt_configuration : [settings.issuer, tolist(settings.audience)]
    ] == [["https://login.example.com/pool", tolist(["client"])]]
    error_message = "Only tokens that our own user pool made for our own client can be accepted."
  }
}

run "each_route_goes_to_its_own_function" {
  command = apply

  assert {
    condition     = aws_apigatewayv2_route.function["POST /webhooks/stripe"].target == "integrations/${aws_apigatewayv2_integration.function["webhook"].id}"
    error_message = "The webhook route has to call the webhook function."
  }
}

run "access_logs_hold_no_personal_data" {
  command = apply

  assert {
    condition = alltrue([
      for field in ["sourceIp", "userAgent", "authorizer", "path"] :
      !strcontains(aws_apigatewayv2_stage.default.access_log_settings[0].format, field)
    ])
    error_message = "The access log can't contain anything that points to a person."
  }
}
