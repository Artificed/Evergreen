locals {
  routes = merge([
    for key, function in var.functions : {
      for route, settings in function.routes : route => merge(settings, { function = key })
    }
  ]...)

  access_log_fields = {
    requestId          = "$context.requestId"
    time               = "$context.requestTimeEpoch"
    route              = "$context.routeKey"
    status             = "$context.status"
    latency            = "$context.responseLatency"
    integrationLatency = "$context.integrationLatency"
    integrationError   = "$context.integrationErrorMessage"
  }

  access_log_format = replace(jsonencode(local.access_log_fields), "\"$context.responseLatency\"", "$context.responseLatency")
}

resource "aws_apigatewayv2_api" "this" {
  name          = var.name
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_authorizer" "access_token" {
  api_id           = aws_apigatewayv2_api.this.id
  name             = "access-token"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    issuer   = var.login.issuer
    audience = values(var.login.client_ids)
  }
}

resource "aws_apigatewayv2_integration" "function" {
  for_each = var.functions

  api_id                 = aws_apigatewayv2_api.this.id
  integration_type       = "AWS_PROXY"
  integration_uri        = each.value.invoke_arn
  payload_format_version = "2.0"

  depends_on = [aws_lambda_permission.live]
}

resource "aws_apigatewayv2_route" "function" {
  #checkov:skip=CKV_AWS_309:Only the routes without a role work without a token
  for_each = local.routes

  api_id               = aws_apigatewayv2_api.this.id
  route_key            = each.key
  target               = "integrations/${aws_apigatewayv2_integration.function[each.value.function].id}"
  authorization_type   = length(each.value.roles) == 0 ? "NONE" : "JWT"
  authorizer_id        = length(each.value.roles) == 0 ? null : aws_apigatewayv2_authorizer.access_token.id
  authorization_scopes = length(each.value.roles) == 0 ? null : [for role in each.value.roles : var.login.scopes[role]]
}

resource "aws_lambda_permission" "api" {
  for_each = var.functions

  statement_id  = "http-api"
  action        = "lambda:InvokeFunction"
  function_name = each.value.name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.this.execution_arn}/*/*"
}

resource "aws_lambda_permission" "live" {
  for_each = var.functions

  statement_id  = "http-api"
  action        = "lambda:InvokeFunction"
  function_name = each.value.name
  qualifier     = each.value.alias
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.this.execution_arn}/*/*"
}

resource "aws_cloudwatch_log_group" "access" {
  #checkov:skip=CKV_AWS_158:CloudWatch already encrypts the logs with a key that AWS manages
  #checkov:skip=CKV_AWS_338:Each environment sets its own number of days
  name              = "/aws/vendedlogs/apigateway/${var.name}"
  retention_in_days = var.log_retention_days
}

resource "aws_apigatewayv2_stage" "default" {
  provider = aws.untagged

  api_id      = aws_apigatewayv2_api.this.id
  name        = "$default"
  auto_deploy = true

  dynamic "route_settings" {
    for_each = aws_apigatewayv2_route.function

    content {
      route_key              = route_settings.value.route_key
      throttling_rate_limit  = local.routes[route_settings.key].requests_per_second
      throttling_burst_limit = local.routes[route_settings.key].burst
    }
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.access.arn
    format          = local.access_log_format
  }
}
