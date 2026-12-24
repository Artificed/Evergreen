resource "aws_cloudwatch_event_rule" "this" {
  name           = var.name
  description    = var.description
  event_bus_name = var.bus_name
  event_pattern  = var.pattern
}

resource "aws_lambda_permission" "this" {
  statement_id  = "event-rule"
  action        = "lambda:InvokeFunction"
  function_name = var.function.name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.this.arn
}

resource "aws_lambda_permission" "live" {
  statement_id  = "event-rule"
  action        = "lambda:InvokeFunction"
  function_name = var.function.name
  qualifier     = var.function.alias
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.this.arn
}

resource "aws_lambda_function_event_invoke_config" "this" {
  function_name = var.function.name

  destination_config {
    on_failure {
      destination = var.failures_arn
    }
  }
}

resource "aws_lambda_function_event_invoke_config" "live" {
  function_name = var.function.name
  qualifier     = var.function.alias

  destination_config {
    on_failure {
      destination = var.failures_arn
    }
  }
}

resource "aws_cloudwatch_event_target" "this" {
  rule           = aws_cloudwatch_event_rule.this.name
  event_bus_name = var.bus_name
  target_id      = "function"
  arn            = var.function.arn

  dead_letter_config {
    arn = var.failures_arn
  }

  depends_on = [aws_lambda_function_event_invoke_config.live, aws_lambda_permission.live]
}
