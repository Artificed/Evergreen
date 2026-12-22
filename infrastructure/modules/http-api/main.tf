locals {
  routes = merge([
    for key, function in var.functions : { for route in function.routes : route => key }
  ]...)
  limits = {
    for route, key in local.routes : route => var.functions[key]
  }

  access_log_fields = {
    requestId          = "$context.requestId"
    time               = "$context.requestTimeEpoch"
    route              = "$context.routeKey"
    status             = "$context.status"
    latency            = "$context.responseLatency"
    integrationLatency = "$context.integrationLatency"
    integrationError   = "$context.integrationErrorMessage"
  }
}

resource "aws_apigatewayv2_api" "this" {
  name          = var.name
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "function" {
  for_each = var.functions

  api_id                 = aws_apigatewayv2_api.this.id
  integration_type       = "AWS_PROXY"
  integration_uri        = each.value.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "function" {
  #checkov:skip=CKV_AWS_309:The hello route is public, and the webhook checks a signature itself
  for_each = local.routes

  api_id    = aws_apigatewayv2_api.this.id
  route_key = each.key
  target    = "integrations/${aws_apigatewayv2_integration.function[each.value].id}"
}

resource "aws_lambda_permission" "api" {
  for_each = var.functions

  statement_id  = "http-api"
  action        = "lambda:InvokeFunction"
  function_name = each.value.name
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
      throttling_rate_limit  = local.limits[route_settings.key].requests_per_second
      throttling_burst_limit = local.limits[route_settings.key].burst
    }
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.access.arn
    format          = jsonencode(local.access_log_fields)
  }
}
