locals {
  searches = {
    "One webhook" = <<-QUERY
      filter event_id = "evt_..."
      | fields @timestamp, function_name, message, outcome, stripe_customer, customer_id, seconds, xray_trace_id
      | sort @timestamp asc
    QUERY

    "One account" = <<-QUERY
      filter customer_id = "demo-..." or stripe_customer = "cus_..."
      | fields @timestamp, function_name, message, event_type, outcome, invoice_id, step, event_id
      | sort @timestamp asc
    QUERY

    "Errors" = <<-QUERY
      filter level = "ERROR"
      | fields @timestamp, function_name, release, message, exception_name, errorMessage, event_id, customer_id
      | sort @timestamp desc
    QUERY
  }
}

resource "aws_cloudwatch_query_definition" "search" {
  for_each = local.is_preview ? {} : local.searches

  name            = "${local.name}/${each.key}"
  log_group_names = [for function in local.functions : "/aws/lambda/${function.name}"]
  query_string    = each.value
}
