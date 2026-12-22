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
}

mock_provider "aws" {
  alias = "untagged"
}

variables {
  name               = "evergreen-test-http"
  log_retention_days = 3

  functions = {
    api = {
      name                = "evergreen-test-api"
      invoke_arn          = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/api/invocations"
      routes              = ["GET /v1/hello", "POST /v1/portal"]
      requests_per_second = 20
      burst               = 40
    }
    webhook = {
      name                = "evergreen-test-webhook"
      invoke_arn          = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/webhook/invocations"
      routes              = ["POST /webhooks/stripe"]
      requests_per_second = 50
      burst               = 100
    }
  }
}

run "only_listed_routes_exist_and_each_has_a_limit" {
  command = apply

  assert {
    condition     = toset(keys(aws_apigatewayv2_route.function)) == toset(["GET /v1/hello", "POST /v1/portal", "POST /webhooks/stripe"])
    error_message = "The API has to expose exactly the listed routes."
  }

  assert {
    condition = {
      for settings in aws_apigatewayv2_stage.default.route_settings :
      settings.route_key => [settings.throttling_rate_limit, settings.throttling_burst_limit]
      } == {
      "GET /v1/hello"         = [20, 40]
      "POST /v1/portal"       = [20, 40]
      "POST /webhooks/stripe" = [50, 100]
    }
    error_message = "Every route needs the limits of the function behind it."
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
