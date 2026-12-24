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
        "GET /v1/hello"           = { roles = [], requests_per_second = 20, burst = 40 }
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

run "only_listed_routes_exist_and_each_has_a_limit" {
  command = apply

  assert {
    condition = keys(aws_apigatewayv2_route.function) == [
      "GET /v1/admin/customers",
      "GET /v1/hello",
      "POST /v1/admin/redrive",
      "POST /v1/demo/session",
      "POST /v1/portal",
      "POST /webhooks/stripe",
    ]
    error_message = "The API has to expose exactly the listed routes."
  }

  assert {
    condition = {
      for settings in aws_apigatewayv2_stage.default.route_settings :
      settings.route_key => [settings.throttling_rate_limit, settings.throttling_burst_limit]
      } == {
      "GET /v1/hello"           = [20, 40]
      "POST /v1/demo/session"   = [2, 5]
      "POST /v1/portal"         = [20, 40]
      "GET /v1/admin/customers" = [20, 40]
      "POST /v1/admin/redrive"  = [20, 40]
      "POST /webhooks/stripe"   = [50, 100]
    }
    error_message = "Every route needs its own limits."
  }
}

run "every_route_only_accepts_the_tokens_of_its_roles" {
  command = apply

  assert {
    condition = {
      for key, route in aws_apigatewayv2_route.function : key => route.authorization_type
      } == {
      "GET /v1/hello"           = "NONE"
      "POST /v1/demo/session"   = "NONE"
      "POST /v1/portal"         = "JWT"
      "GET /v1/admin/customers" = "JWT"
      "POST /v1/admin/redrive"  = "JWT"
      "POST /webhooks/stripe"   = "NONE"
    }
    error_message = "A route with a role has to check the token."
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
    error_message = "Without the scope, API Gateway would also accept an ID token or the token of another role."
  }

  assert {
    condition = [
      for settings in aws_apigatewayv2_authorizer.access_token.jwt_configuration : [settings.issuer, tolist(settings.audience)]
    ] == [["https://login.example.com/pool", tolist(["client-for-guests", "client-for-operators"])]]
    error_message = "Only tokens that our own user pool made for our own clients can be accepted."
  }
}

run "each_route_goes_to_its_own_function" {
  command = apply

  assert {
    condition     = aws_apigatewayv2_route.function["POST /webhooks/stripe"].target == "integrations/${aws_apigatewayv2_integration.function["webhook"].id}"
    error_message = "The webhook route has to call the webhook function."
  }
}

run "the_api_only_calls_the_version_with_the_traffic" {
  command = apply

  assert {
    condition     = { for key, permission in aws_lambda_permission.live : key => permission.qualifier } == { api = "live", webhook = "live" }
    error_message = "API Gateway has to be allowed to call the alias."
  }

  assert {
    condition     = alltrue([for integration in aws_apigatewayv2_integration.function : endswith(integration.integration_uri, ":live/invocations")])
    error_message = "A request without the alias would reach a release that nobody has tried yet."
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

run "the_access_log_has_the_latency_as_a_number" {
  command = apply

  assert {
    condition = jsondecode(replace(
      aws_apigatewayv2_stage.default.access_log_settings[0].format, "$context.responseLatency", "123"
    )).latency == 123
    error_message = "CloudWatch only compares numbers, so a text can't be measured."
  }

  assert {
    condition     = output.access_log_name == "/aws/vendedlogs/apigateway/evergreen-test-http"
    error_message = "The objectives are measured in this log."
  }
}
